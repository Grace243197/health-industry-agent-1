# 变更声明（CHANGELOG）

> 本文件记录每一轮**实质改动**：改了什么、为什么改、怎么验证、怎么回滚。
> 详细过程与实测输出在 `docs/` 下对应文档里，这里只留索引与结论。

当前仓库版本：**v14-web-search**（2026-12-02）

---

## 版本总览

| 版本 | 日期 | 一句话 | 详细说明 |
|---|---|---|---|
| V1 骨架 | 2026-10 | 五阶段流程 + 目录 + 交接文件 | — |
| V2 修复版 | 2026-11-17 | 真实性修复、去重、真实采集、证据核验、知识库更新、报告生成 | `docs/v2-gap-report.md`、`docs/v1-changelog.md` |
| V3 | 2026-11-23 | 打通 PDF 入库（此前抓下来的 PDF 从未进知识库）+ 环境隔离 + 联网探针 | `docs/v3-env-and-pdf-20261123.md` |
| V3.1 | 2026-11-23 | 问一句 → 带 `[Sxxx]` 出处的答案 → 导出 PDF → 网页点按钮下载 | `docs/v3.1-ask-report-ui-20261123.md` |
| V4 | 2026-11-23 | 多 Agent 运行时起步：公共内核 + 同步机制 + 采集 Agent + 校验 Agent | `docs/v4-agents-collector-verify-20261123.md` |
| V5 | 2026-11-23 | 生成 Agent（双源强制 + 证据索引）+ 调度 Agent（subprocess 隔离 + 审计 + 回退一次） | `docs/v5-generator-dispatcher-20261123.md` |
| V6 | 2026-11-23 | 知识库 Agent：staging/frozen/archive 两分法 + registry 账本 + 人工冻结闸门（五个 Agent 全部可运行） | `docs/v6-knowledge-agent-20261123.md` |
| V7 | 2026-11-30 | 无 key 也能跑的五 Agent 链路（harvest/ingest/draft/pipeline）+ 网页链路模式 + PubMed 反爬墙修复 | `docs/v7-pipeline-web-20261130.md` |
| V8 | 2026-11-30 | 密钥问题结论（三条合法路径）+ `probe_llm` 端点自检 + 脚本链路的驳回回退 | `docs/v8-rollback-llm-probe-20261130.md` |
| V9 | 2026-12-01 | 人工闸门搬到网页：`/kb` 审批页（批准冻结 / 归档），不需要 key | `docs/v9-approval-ui-20261201.md` |
| V10 | 2026-12-01 | 修实跑暴露的问题：只冻结本轮来源、URL/PMID 去重、摘要截断、预检标签诚实化、空库自检失败 | `docs/v10-runtime-fixes-20261201.md` |
| V11 | 2026-12-01 | 中文优先（术语映射）、历史提问 + 搜索、unslop 重做网页、清理旧数据 | `docs/v11-chinese-history-ui-20261201.md` |
| V12 | 2026-12-02 | 中文答案（机翻/模型）、历史网页回看、根目录 `.env` 统一 key、相关性闸门 | `docs/v12-chinese-output-history-web-20261202.md` |
| V12.1 | 2026-12-02 | 自检脚本不再打印完整 key；key 格式预检；补 PowerShell 与 401 排查说明；单测 96 | 同上 |
| V13 | 2026-12-02 | 旧库迁移为 41 份来源/41 卡/9 主题页；Agent 默认模式；模型可选；主题页浏览 | `docs/v13-industry-kb-20261202.md`、`docs/kb-gap-report-20261202.md` |
| V14 | 2026-12-02 | **接入真正的联网搜索（Bing）+ 优化网页启动/关闭速度** | 本文件下方 V14 节 |

---

## V14（2026-12-02）逐项说明：接入真正联网搜索 + 优化前端速度

### 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `tools/web_search.py` | **新增** | 通用网页搜索引擎：Bing 直连（国内可直达，零 API key），返回 title/url/snippet；支持 `fetch_page(url)` 抓取正文 |
| `tools/industry_report.py` | 修改 | 新增 `_add_search_sources()`：生成行业报告时自动搜索+抓取前 5 个网页，写入 staging 并作为 C 级证据送入报告 prompt |
| `tools/web_ui.py` | 修改 | ① 首页历史记录加内存缓存（仅在文件变更时重读，不再每次遍历 output/ 下所有文件）；② `industry_report` 改为延迟导入（不用行业报告模式时不加载）；③ `server.daemon_threads = True` 让 Ctrl+C 秒关 |
| `requirements.txt` | 修改 | 添加 `ddgs>=9.0`（DuckDuckGo 库，作为搜索备用通道） |
| `启动网页.cmd` | **新增** | 双击一键启动：自动杀旧端口进程 + 开浏览器 + 中文提示 |

### 2. 为什么

- **之前没有真正的联网搜索**：行业报告只抓 4 个固定 URL（NHS/WHO/NICE/AASM），Agent 采集只走 PubMed/EuropePMC 学术 API。用户问什么主题都拿不到市场数据、新闻、行业报告。
- **网页开/关慢**：每次刷新首页都遍历 `output/` 下所有报告文件逐个读标题 → O(n) 文件 I/O；Ctrl+C 后线程未设为 daemon → 等所有连接超时才退出。

### 3. 怎么验证

- `web_search.search_web("睡眠监测 市场", 3)` → 0.5s 命中 3 条（Bing）
- `web_search.search_web("sleep apnea CPAP market", 3)` → 命中 3 条（oup.com, britannica.com, sleepfoundation.org）
- `web_search.fetch_page(url)` → 6000 字以内正文
- 网页首页刷新：首次 ~0.15s（含读文件），后续命中缓存 ~0.01s

### 4. 怎么回滚

```bash
git revert ffd5838
# 如需去掉 ddgs 依赖：pip uninstall ddgs -y
```

### 5. 关于开源搜索项目的调研结论

交叉验证了以下候选：

| 项目 | 适用？ | 原因 |
|---|---|---|
| `ddgs`（deedy5/ddgs） | ⚠️ 已安装但网络不通 | DuckDuckGo/Google/Bing 等全部后端在本网络超时 |
| SearXNG（Docker） | ⚠️ 过重 | 需要 Docker，70+ 引擎但对于本课程项目过于重型 |
| OpenSERP（Go） | ❌ | Go 服务端，需额外部署 |
| zero-api-key-web-search | ⚠️ | 底层也是 DuckDuckGo，网络不通 |

**结论**：本项目网络环境下，Bing 直连（urllib）是唯一可用的免费方案。ddgs 库已安装作为备用通道，网络恢复后自动生效。

### 6. V14.1 增量（2026-12-02 晚）：Agent 调研模式也接入联网搜索

| 路径 | 类型 | 内容 |
|---|---|---|
| `tools/ask_report.py` | 修改 | 新增 `_pipeline_web_search()`：Agent 链路完成后搜 Bing + 抓取前 3 页，合并进 evidence 再交给模型；`fetch_page` 返回 `(text, title)` 二元组，优先用页面真 `<title>` |
| `tools/web_ui.py` | 修改 | Agent 模式进度步骤增加「Bing 联网搜索补充」 |

**为什么**：V14 初版只给"行业报告"模式接了联网搜索，"Agent 调研"仍只走 PubMed/EuropePMC，用户实测截图显示只命中 4 条本地来源（S028-S032），模型直言"信息严重不足"。Agent 调研是查找新证据的主要入口，必须也能搜网页。

**怎么验证**：
- Agent 调研"帮我调研一下睡眠行业"：pipeline 跑完后自动搜 Bing + 抓取前 3 页，evidence 从 4 条增加到 7 条（含 C 级网页来源）
- `method_note` 标注"五 Agent 链路（模型组织答案；采集真实联网 + Bing 联网搜索）"
- 接口兼容：无网络或搜索失败时不影响 pipeline 结果，仅跳过 web 搜索

**commit**：`bcc033b`（本地，待推送）

---

### 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `tools/migrate_kb.py` | 新增 | 迁移 W3/W2/当前测试库，补 10 篇精选 PubMed，重建 41 份来源/41 卡/9 主题页/registry |
| `knowledge-agent/knowledge_base/` | 重建 | 新增 `sources/`、`cards/`、`topics/`、`claims/`、`frozen/`、README、pending_sources |
| `tools/ask_report.py` | 修改 | 中英同义词归并检索；宽问题优先产品/招聘/纪要；Agent 最终答案接模型；S/SRC 双编号兼容 |
| `tools/web_ui.py` | 修改 | Agent 调研/快速问答模式；模型下拉；批准人说明；`/kb/topics` 主题页浏览 |
| `generator-agent/agent/draft.py` | 修改 | 摘要优先 RESULTS/CONCLUSIONS 与结果数字，修正小数断句 |
| `dispatcher-agent/pipeline.py` | 修改 | 选源用英文检索词，报告标题仍用原问题；S/SRC 双编号 |
| `verify-agent/precheck.py` / `shared-core/model.py` | 修改 | 兼容 S 与 SRC 编号 |
| `docs/v13-...md` / `docs/kb-gap-report-...md` | 新增 | 迁移说明与对照任务书的缺口 |

### 2. 为什么

网页当前只有 4 条测试来源，且旧库（W3 10 份 + W2 19 卡）一直没迁进来；任务书要求 40 份、9 主题页、4 类资料、每方向 ≥6。网页还把 Agent 做成勾选项、批准人没有解释、模型不可选。

### 3. 怎么验证

- `knowledge-agent --check`：registry 41 条，frozen=41；`generator-agent --check` 双源通过。
- 方向：RD24 / CL20 / AD7 / PC8；类型：论文16 / 招聘11 / 百科8 / 产品4 / 会议2；等级 A14 / B2 / C25。
- 快速问答“睡眠健康行业调研”：中文模型回答，引用 S003/S004/S006/S007/S011/S012。
- Agent 调研“CPAP 依从性对心血管结局有什么影响”：中文模型回答引用 S028/S029，指出依从性与 MACCE 风险降低相关、整体 CPAP 未预防心血管事件。
- `/kb/topics` 200，9 页；`/kb/topic/RD_sensors_and_algorithms.md` 200。
- 单测：10+9+17+19+21+23 = **99 全过**。

### 4. 怎么回滚

```bash
git revert <本轮 commit>
```

旧库备份在系统临时目录 `kb-backup-*`（不在仓库内）。

### 5. 边界

- 41 份中 25 份是 C 级（百科/纪要/手册/招聘），只能当线索；
- 9 个主题页仍基于旧 10 份资料，新增 31 份未系统整合；
- 缺市场规模、竞争格局、医保/注册政策等行研核心数据；
- claims/evidence/relations 只迁移了部分。

详见 `docs/kb-gap-report-20261202.md`。

---

## V12.1（2026-12-02）逐项说明

### 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `tools/probe_llm.py` | 修改 | 「配置来源」只打印 `.env` 路径，不再把整个 env 字典（含完整 key）打出来 |
| `tools/ask_report.py` | 修改 | ① key / base URL / model 统一从 `.env` 读取（此前 base URL 只读环境变量，Token Plan 会被打到默认百炼地址）；② key 格式预检放宽，接受 `sk-sp-...` Token Plan；③ 明显残缺的值才回退本地 |
| `tools/tests/test_probe_llm.py` | 新增 | 断言 resolve 只返回路径，日志中不出现 key 值 |
| `tools/tests/test_history.py` | 修改 | 新增 key 格式判断测试（含 `sk-sp-`） |
| `README.md` / `docs/v12-...md` / `.env.example` | 修改 | 补 Token Plan 端点、PowerShell 与 401 排查说明 |

### 2. 为什么

用户按 PowerShell 命令运行时，`.venv\Scripts\python.exe` 被当成模块名；同时 `probe_llm.py` 的「配置来源」把 `.env` 字典原样格式化，导致完整 key 出现在终端输出里。这是安全问题，必须立即修。

### 3. 怎么验证

- `python -m unittest discover -s tools/tests -q`：20 个工具测试全过（总 96）。
- 再次运行 `probe_llm.py`：只显示打码 key 与 `.env` 路径，不再出现完整值。
- 401 仍会如实显示，不会把失败伪装成通过。
- 明显残缺的 key 会在网页回答前被格式预检挡住，直接回退中文的本地汇总。
- QwenCloud Token Plan（`sk-sp-...`）实测：`https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1` + `qwen3.6-flash`，`probe_llm.py` 约 2 秒返回 `pong`；网页真实提问返回带 `[SRC001]/[SRC002]` 的中文答案。

### 4. 怎么回滚

```bash
git revert <本轮 commit>
```

---

## V12（2026-12-02）逐项说明

### 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `tools/translate.py` | 新增 | MyMemory 免费机翻 + Google 兜底 + `output/translation_cache.json` 缓存 |
| `tools/ask_report.py` | 修改 | 证据补 `text_zh`；本地检索要求 ≥2 个主题词；结果写 `_result.json` 快照；报告中文在前、英文原文可查；链路展示报告与 PDF 也用中文要点重建 |
| `tools/web_ui.py` | 修改 | 历史链接 `/report/<时间戳>` 渲染结果页；证据表中文为主、英文原文折叠；兼容旧 Markdown |
| `shared-core/config.py` + 五份副本 | 修改 | 统一读取根目录 `.env`，Agent 自己的 `.env` 可覆盖 |
| `.env.example` | 新增 | 根目录 key 模板（百炼 / Ollama） |
| `research-collector-agent/agent/search/free.py` | 修改 | OpenAlex 只收 DOI 条目，元数据页不再入来源 |

### 2. 为什么

截图里「睡眠行业调研」只命中 `sleep`，却返回 CPAP 论文，且答案整段英文；历史点进去是裸 Markdown，没有“问题 + 答案 + 证据”的结构。

### 3. 怎么验证

- 单测：10+9+17+19+21+18 = **94 全过**。
- `睡眠行业调研`：本地 0 条命中，返回中文“没有足够相关原文”的说明。
- `CPAP 依从性`：中文答案 4 条 / 2 个来源；表格中文在前、英文原文可展开；PDF 中文正常。
- 五 Agent 链路：`CPAP 依从性与心血管结局` 中文答案与 PDF 正常；快照写入 `_result.json`。
- `/report/20261202-092515` 200，包含「返回历史」「中文要点为机器翻译」「英文原文」。
- 根 `.env` 测试：临时写 key 后 `dispatcher-agent --check` 显示「真实模型」，测试后删除。

### 4. 为什么没有直接换 Open WebUI

2026-12-02 GitHub API 核实：Open WebUI 160,002 star（Svelte/FastAPI/Docker）、chatbot-ui 33,306（Next.js）、assistant-ui 13,500（React）、Gradio 44,216（Python）。它们都需要额外构建链或服务依赖，和当前「一条命令、只监听 127.0.0.1、离线可演示」冲突；本轮复用 MyMemory 翻译组件，界面继续零依赖。

### 5. 怎么回滚

```bash
git revert <本轮 commit>
```

历史、快照、翻译缓存都在 `output/`（未入库），回滚代码不影响本机记录。

详见 `docs/v12-chinese-output-history-web-20261202.md`。

---

## V11（2026-12-01）逐项说明

### 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `tools/zh_terms.py` | 新增 | 中文术语 → 英文检索词（45 个睡眠/临床/行业词），只做词级替换 |
| `tools/ask_report.py` | 修改 | 默认中文→英文检索；本地模式优先读五 Agent 知识库；写 `output/history.jsonl`；片段按词边界截断 |
| `dispatcher-agent/pipeline.py` / `run_cli.py` | 修改 | 新增 `--search-query`：标题保留原问题，采集用英文检索词 |
| `tools/web_ui.py` | 重写界面 | 中文优先布局、历史提问 + 搜索、统一 ink + 青绿视觉、证据等级点 |
| `generator-agent/agent/draft.py` | 修改 | 报告头注明「证据要点保留原文语言，未做机器翻译」 |
| `tools/tests/test_history.py` | 新增 | 8 个单测：中文映射、历史写入/回填/搜索、首页搜索框 |

### 2. 为什么

中文直接查英文素材命中率为 0；实测未翻译的「CPAP 依从性与心血管结局」会采到新生儿 CPAP 文献。历史只按时间戳存文件名，找不到「上次问的是什么」。旧界面是默认蓝按钮 + 多色胶囊 + 860px 窄列，按 unslop 九轮规范重做。

### 3. 怎么验证

- 单测：10+9+17+19+21+13 = **89 全过**。
- 中文链路：`CPAP 依从性与心血管结局` → 检索词 `CPAP adherence cardiovascular outcomes` → 2 条成人 CPAP 心血管文献，PDF 正常。
- 本地模式：同主题命中 4 条片段 / 2 个来源（同一论文的不同段落）。
- 网页：`/`、`/kb`、`/health`、`/?q=CPAP` 均 200；历史 2 条可搜索；PDF 下载 200，非法文件名 404。
- 首页/结果页/审批页用 Edge 无头截图核对，确认预览卡为深色、按钮不换行、时间不再溢出。

### 4. 清理

删除 `output/`、各 Agent 的 `reports/sources/claims/verifications/audit/traces`、V1 根目录 `knowledge_base/`、`runs/demo`、`runs/smoke-*`、`__pycache__/`。保留代码、`docs/`、`inbox/`、交接包 zip、第 10 周汇报 pptx。

### 5. 怎么回滚

```bash
git revert <本轮 commit>
```

历史与报告在 `output/`（未入库），回滚代码不影响本机历史文件。

详见 `docs/v11-chinese-history-ui-20261201.md`。

---

## V10（2026-12-01）逐项说明

### 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `research-collector-agent/agent/harvest.py` | 修改 | URL/PMID 去重；PubMed 摘要从结构化标签开始截；元数据页/过短正文判失败 |
| `research-collector-agent/run_cli.py` | 修改 | `--harvest --json` 机器可读输出；重复跳过统计 |
| `research-collector-agent/agent/search/free.py` | 修改 | PubMed `sort=relevance`；跨后端按 PMID/DOI 去重 |
| `knowledge-agent/agent/knowledge.py` | 修改 | 入库时同一 URL 换编号直接拒绝 |
| `generator-agent/agent/draft.py` | 修改 | 保留换行短句、词边界截断、去段落标签、报告内去重、主题相关性过滤 |
| `generator-agent/run_cli.py` | 修改 | 双源检查未通过时 `--check` 返回 1 |
| `verify-agent/precheck.py` | 修改 | `method=rule_overlap`、`independent=false` 并写进报告 |
| `dispatcher-agent/pipeline.py` | 修改 | 只冻结本轮新采来源；无新增则跳过冻结复用基线；`--json` 解析 |
| `dispatcher-agent/run_cli.py` | 修改 | 打印本轮来源、重复数、规则抽检说明 |
| 六个测试文件 | 修改 | 新增 10 个单测（71 → 81） |

### 2. 为什么

实跑发现：冻结会选上一轮 staging（报告跑题）；同一 PMID 被登记成 SRC001/003/006（同一论文当多条证据）；规则预检的 claim 摘自原文，恒 100% 通过；摘要被作者名单挤掉且截断在词中间；空库自检仍打印 `[OK]`。这些让"链路跑通"看起来比实际更可信。

### 3. 怎么验证

- 单测：10+9+17+19+21+5 = **81 全过**。
- 干净目录首次链路：六段 OK，`本轮来源：SRC001、SRC002`，片段无作者名单、无 `health METHODS:`。
- 同 query 第二次：`URL/PMID 重复跳过 2 条`、`本轮无新增来源，冻结步骤跳过`；registry `2 条 / 2 个唯一 URL / 0 重复`。
- 空库 `generator-agent --check`：打印 `[FAIL]` 且退出码非零。

### 4. 怎么回滚

```bash
git revert <本轮 commit>
```

运行产物均在 `.gitignore` 内，不需要清理仓库。

详见 `docs/v10-runtime-fixes-20261201.md`。

---

## V9（2026-12-01）逐项说明

### 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `tools/web_ui.py` | 修改 | 新增 `GET /kb`、`POST /kb/freeze`、`POST /kb/archive`；首页加入口 |
| `knowledge-agent/run_cli.py` | 修改 | 新增 `--archive SRCxxx` 脚本入口 |
| `tools/tests/test_web_ui.py` | 新增 | 5 个单测：文件名白名单、registry 容错、staging 行含冻结表单 |

### 2. 为什么

上一轮审计的缺口是"人工闸门只在命令行"，演示时看不出门在哪。搬到网页后，
staging 条目上直接有「批准冻结」表单，批准人必填，批准后 registry 变成 `frozen + approved_by + v2`。

### 3. 怎么验证

```bash
.venv\Scripts\python.exe tools/web_ui.py
# 打开 http://127.0.0.1:8000/kb
```

冒烟实测：`GET /kb 200`；空批准人 `400 被拒`；填"王五" `200`，registry 回读 `frozen 王五 v2`；
重复冻结 `400`；归档 `200`；非法 source_id `400`。

测试：五套 8+8+13+17+20 加网页层 5 = **71 全过**。

### 4. 边界

- 网页无鉴权，只监听 127.0.0.1，本机演示用；
- 批准人只是字符串，没有账号体系；
- 归档没有"理由"字段；
- 所有写操作都经 `run_cli.py`，网页不直接改文件。

详见 `docs/v9-approval-ui-20261201.md`。

---

## V8（2026-11-30）逐项说明

### 0. 密钥结论（先查后做）

本机 `DASHSCOPE_API_KEY` / `AGENT_API_KEY` / `OPENAI_API_KEY` / `OPENAI_BASE_URL` 全部未配置，
项目内无 `.env`，Ollama 也没装。

两条不能走：① 不能借用 Qwen Code 的登录凭据（不是 DashScope key，提取属凭据滥用）；
② 不能用 GitHub 上公开泄露的 key（未授权访问 + 已被吊销 + 可能中转窃取内容）。
三条合法路径：百炼新用户额度 / 本机 Ollama / 继续规则模式。

### 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `tools/probe_llm.py` | 新增 | 模型端点自检：最小请求、按状态码给结论、密钥打码、无 key 给三条路径 |
| `verify-agent/run_cli.py` | 修改 | `--precheck --json` 输出机器可读结果 |
| `generator-agent/agent/draft.py` | 修改 | `draft_report(..., exclude=[...])` 支持排除被驳回来源 |
| `generator-agent/run_cli.py` | 修改 | `--draft --exclude SRC001,SRC002` |
| `dispatcher-agent/pipeline.py` | 修改 | `_plan_rollback` / `_count_verdicts`；链路里执行"驳回→重写→复核"一次 |
| 测试 | 新增 | 生成 +1、调度 +2，总数 63 → 66 |

### 2. 怎么验证

```bash
python tools/probe_llm.py                      # 无 key 时给三条路径，退出码 2
cd dispatcher-agent && python run_cli.py --pipeline "..." --approve 李四 --limit 1
python -m unittest discover -s tests           # 五个目录合计 66
```

实测：链路六段全 OK（`verified: 2`）；五套单测 8+8+13+17+20=66 全过；探针无 key 提示正确。

### 3. 边界

- 规则模式下 claim 摘自原文，`contradicted` 几乎不出现，回退分支主要靠单测覆盖；
- 真实模型仍未接入，`probe_llm` 只验证端点连通性；
- 审批界面、轻量模式的双源强制仍未做。

详见 `docs/v8-rollback-llm-probe-20261130.md`。

---

## V7（2026-11-30）逐项说明

### 0. 动手前的审计

`sync_core --check` 5 个一致；五个 `--check` 全 OK；52 个单测全过；PDF 中文可读回。
结论：V3~V6 功能完整，但**没有 key 时链路跑不动**（采集不写卡、生成不出稿），本轮补这个。

### 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `research-collector-agent/agent/harvest.py` | 新增 | 脚本采集：检索→抓原文→落来源卡；PubMed 走 E-utilities；识别反爬墙 |
| `research-collector-agent/run_cli.py` | 修改 | 新增 `--harvest` / `--limit` |
| `knowledge-agent/run_cli.py` | 修改 | 新增 `--ingest`、`--freeze --by` |
| `generator-agent/agent/draft.py` | 新增 | 规则模板出稿（要点 + 证据索引 + 局限） |
| `generator-agent/run_cli.py` | 修改 | 新增 `--draft` / `--limit` |
| `dispatcher-agent/agent/tools.py` | 修改 | 抽出 `execute()`，供脚本链路复用超时/编码/审计 |
| `dispatcher-agent/pipeline.py` | 新增 | 四段串联 + 校验准备 + PDF |
| `dispatcher-agent/run_cli.py` | 修改 | 新增 `--pipeline` / `--approve` / `--limit` / `--no-pdf` |
| `verify-agent/run_cli.py` | 修改 | `--precheck` 支持 `--claims` 指定本次断言目录 |
| `tools/ask_report.py` | 修改 | 新增 pipeline 模式，答案取报告要点，产物复制到 `output/` |
| `tools/web_ui.py` | 修改 | 首页新增「五 Agent 链路」开关与批准人输入 |
| 测试 | 新增 | 采集 +3、生成 +3、调度 +5，总数 52 → 63 |

### 2. 为什么

老师要看的最终形态是"问一句 → 有出处 → PDF → 下载"。链路虽然齐了，但没有 key 时
采集不落卡、生成不出稿，网页只能显示"没检索到"，等于演示不了。脚本模式让这条链在没有
模型的情况下也能产出**真实**素材与报告，同时不绕过人工闸门。

### 3. 怎么验证

```bash
python tools/sync_core.py --check
cd dispatcher-agent && python run_cli.py --pipeline "CPAP adherence cardiovascular outcomes" --approve 张三 --limit 2
```

实测六段全 OK，报告 2 条要点（均 A 级、带 SRC 编号），预览分布 `{'verified': 2}`；
网页勾选链路模式后 POST 返回 200，下载 PDF 24,247 字节且以 `%PDF` 开头。

### 4. 本轮修的三个真问题

1. **PubMed 反爬墙被当原文**：抓到 "Cookies must be enabled" 就入库 → 改走 E-utilities，并加反爬墙识别（正文<200 字符 + cookie/captcha 关键词 → 判失败）。
2. **摘录只存 800 字符**，摘要正文被截断在作者单位里 → 提到 4000。
3. **规则出稿摘到元数据/作者名单** → 改为「最内层小节 → 去表格与引用行 → 拼段 → 按句挑最长」。

### 5. 边界

- 仍是规则模式，报告明确写"未调用模型"；
- 校验仍是规则预检，不是模型 verdict；
- 脚本链路未实现"驳回后二次出稿"（模型模式的 `after_tools` 回退仍在）；
- 网页只监听本机，无鉴权。

详见 `docs/v7-pipeline-web-20261130.md`。

---

## V6（2026-11-23）逐项说明

### 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `knowledge-agent/` | 新增 | `agent/knowledge.py`（两分法 + 闸门）、8 个工具、20 个单测 |
| `shared-core/model.py` | 修改 | 新增 `$sid` / `$approver` 占位符，供离线演示冻结流程 |
| `dispatcher-agent/agent/agentrc.py` | 修改 | 路由规则收窄：`list_agents` 不再抢"列出…"，来源/素材/冻结归知识库 |
| `docs/v6-...md`、`CHANGELOG.md`、`README.md`、`.gitignore` | 修改 | 文档与运行产物忽略 |

### 2. 为什么

知识库是证据链的中转仓库，也是老师最看重的"人工闸门"落点。补上它，五个 Agent 才齐，
`run_knowledge` 不再返回"入口不存在"。

### 3. 怎么验证

```bash
cd dispatcher-agent && python run_cli.py --check    # 四个下游入口全部"存在"
cd knowledge-agent && python run_cli.py --check     # 8 个工具；staging/frozen/archive/registry 状态
cd knowledge-agent && python run_cli.py --task "预处理 research-collector-agent/sources/SRC007.md"
cd knowledge-agent && python run_cli.py --task "把 SRC007 冻结进基线库，批准人：张三"
```

实测：SRC007（论文）判 A 并冻结为 v2、approved_by=张三；SRC001（产品手册）判 C 留在 staging；
调度 `--task "列出所有来源"` 经 `run_knowledge` 返回两条并落审计。五个 Agent 共 52 个单测全过。

### 4. 本轮修掉的四个 bug

1. `self.archive` 属性覆盖了 `archive()` 方法 → 改名 `archive_dir/staging_dir/frozen_dir`。
2. 来源卡是表格体（`| **来源编号** | SRC001 |`）而解析器只认 `- source_id:` → 双格式兼容，编号与标题不再丢。
3. 学术论文判成 C（特征词缺"论文/学术/同行评审"）→ 补齐后判 A。
4. 调度 `list_agents` 抢走"列出所有来源" → 收窄路由规则。

### 5. 边界

- 真实模型仍未接入，判级与生成质量未验证；
- 四段链路只能分段调，未一次性串通；
- 人工闸门只在工具层，没有审批界面；
- `ask_report` / 网页仍走 V3.1 链路。

详见 `docs/v6-knowledge-agent-20261123.md`。

---

## V5（2026-11-23）逐项说明

### 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `generator-agent/` | 新增 | 5 工具；`preflight()` 双源强制；证据索引带 A/B/C |
| `dispatcher-agent/` | 新增 | 7 工具；subprocess 调下游 + 超时/失败如实回报 + `audit/audit_log.jsonl` |
| `shared-core/core.py` | 修改 | 新增 `after_tools` 扩展点，供调度实现"驳回回退一次" |
| `shared-core/model.py` | 修改 | `$q` 清洗任务动词；新增 `$task` 透传原句 |
| `shared-core/config.py` | 修改 | 增加 `settings` / `project_root` / `project_path` |
| `tools/sync_core.py` | 修改 | 内核版本 `20261123.5`；修复被 PowerShell 改坏的文件 |
| `docs/v5-...md`、`README.md`、`.gitignore` | 新增/修改 | 文档与运行产物忽略 |

### 2. 为什么

老师要求"生成 + 评判互相检查"。生成 Agent 与校验 Agent 配对后，才能构成真正的互检闭环；
调度 Agent 是"用户只和一个入口对话"的落点，也是"部署隔离"的证明。

### 3. 怎么验证

```bash
python tools/sync_core.py --check                         # 4 个 Agent 指纹一致 20261123.5
cd generator-agent && python run_cli.py --check           # 5 工具；双源缺失时拒绝生成
cd dispatcher-agent && python run_cli.py --check          # 7 工具；3 个下游存在，知识库缺失 WARN
```

实测：四个 Agent 单元测试 5+8+9+10=32 全过；调度真实调用采集成功（27.9 秒），
审计落 1 行，下游返回 European PMC 的 OSAHS 监测文献。

### 4. 本轮修掉的三个真 bug

1. 生成 Agent 中文检索把整句当一个 token → 改为二元组切分，整句也能命中。
2. 调度子进程 UTF-8/GBK 编码不一致 → "驳回"识别失败；改为注入 `PYTHONIOENCODING=utf-8`。
3. `$q`（检索词）与 `$task`（原句）混用 → 下游拿不到动词不干活；拆成两个占位符。

另有一次自伤事故：用 PowerShell `Set-Content` 改含中文的 `sync_core.py`，导致 UTF-8 被读成 ANSI、
注释与代码粘连报 `IndentationError`；已整份重写，并记录"此机器不要用 PowerShell 改中文源文件"。

### 5. 边界

- **知识库 Agent 仍未实现**，`run_knowledge` 会如实返回"入口不存在"；
- 全部只跑过离线假模型，真实生成质量与 verdict 未验证；
- 完整四段链路（采集→知识库→生成→校验）尚未串通；
- `ask_report` / 网页仍走 V3.1 自己的链路。

详见 `docs/v5-generator-dispatcher-20261123.md`。

---

## V4（2026-11-23）逐项说明

### 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `shared-core/` | 新增 | 唯一真源：`config / model / core / memory / toolkit / prompts_base` 六个文件 |
| `tools/sync_core.py` | 新增 | 把内核分发到各 Agent 目录，`--check` 比对指纹（CORE_VERSION `20261123.1`） |
| `research-collector-agent/` | 新增 | 采集 Agent：5 个工具，`free`/`qwen`/`both` 三个检索后端 |
| `verify-agent/` | 新增 | 校验 Agent：4 个工具 + 规则预检 + 红队四例 |
| `.gitignore` | 修改 | 忽略 `*/sources|traces|claims|verifications` 等运行产物 |
| `README.md` | 修改 | V4 横幅与多 Agent 使用说明 |

### 2. 为什么这么切

- **一个内核 + 五份配置**：五个 Agent 的差别只有"提示词、工具集、产物格式、模型与步数"，没必要写五套循环。
- **每个目录自包含**：任务书要求能进目录跑 `run_cli.py`，老师要看"部署隔离"，所以内核是生成进去的副本，靠 `sync_core.py` 防漂移。
- **先做采集 + 校验**：这是"≥2 个 Agent 互相检查"的最小可验证闭环，且不依赖知识库/调度先完工。

### 3. 怎么验证

```bash
python tools/sync_core.py --check                          # 两个 Agent 内核指纹一致
cd research-collector-agent && python run_cli.py --check   # 5 个工具，[OK]
cd verify-agent && python run_cli.py --check               # 4 个工具，[OK]
python run_cli.py --precheck                               # 16 条 W2 断言出初判
python -m unittest discover -s tests                       # 红队四例 + 内核冒烟
```

实测：采集 `free` 后端真实命中 PubMed（4.92 秒）；红队四例 4/4 符合预期；测试 5 + 8 全过。

### 4. 边界（不许含糊）

- `qwen` 检索后端**未实测**（无密钥），`search_info` 的真实层级仍未确认；
- 采集**没有**自动拆子问题（GPT Researcher 的 planner 属下一轮）；
- 校验的最终 verdict **没有**跑过真实模型，现有的是规则预检 + 红队；
- 知识库 / 生成 / 调度三个 Agent 未开工；
- 尚未接入 `ask_report`，问答页仍走 V3.1 自己那条链路。

详见 `docs/v4-agents-collector-verify-20261123.md`。

---

## V3.1（2026-11-23）逐项说明

### 1. 改了什么

| 文件 | 类型 | 内容 |
|---|---|---|
| `tools/ask_report.py` | 新增 | 问题 → 拆关键词 → 本地检索 → 证据去重 → 组织答案 → `output/<时间戳>_report.md`/`.pdf` |
| `tools/report_pdf.py` | 新增 | Markdown → A4 PDF（`fpdf2` + 系统中文 TTF 自动探测，`REPORT_FONT` 可覆盖） |
| `tools/web_ui.py` | 新增 | 本地网页窗口：`GET /` 提问、`POST /ask` 出结果、`GET /download/...` 下载 |
| `requirements.txt` | 修改 | 增加 `fpdf2>=2.7` |
| `README.md` | 修改 | V3.1 横幅、工具表三行、快速演示三步 |
| `PORTABLE_SETUP.md` | 修改 | 依赖说明、中文字体、§2.5 快速演示、目录表 |
| `docs/v3.1-ask-report-ui-20261123.md` | 新增 | 需求对照、实现细节、实测输出、边界与回滚 |

### 2. 为什么改

用户对最终形态的要求是："直接问一个问题，它能回答；想要的报告是 PDF 格式；有一个窗口可以下载这份报告。"

改之前：仓库只能检索（`kb_search.py` 吐 JSON），**没有任何 PDF 写出代码**，也**没有任何界面**。改之后：这条链路可以端到端跑通，并把"证据出处"做成报告里的硬结构（每条片段带 `[S001]` 与 A/B/C 等级）。

### 3. 怎么验证

```bash
# 建库
.venv\Scripts\python.exe tools/ingest.py --run-id demo

# 命令行生成报告
.venv\Scripts\python.exe tools/ask_report.py "LANMAO 睡眠记录仪与多导睡眠监测对比" --no-llm

# 网页窗口
.venv\Scripts\python.exe tools/web_ui.py     # http://127.0.0.1:8000
```

实测（2026-11-23）：

- PDF 反向校验：`页数 2 / 字符数 3447 / 含中文结论 True / 含来源编号 True`
- 网页端点：`/health 200`、`/ 200 含表单`、`POST /ask 200 6385 字节`、`/download/<pdf> 200 且首 5 字节为 %PDF-`
- 越权拦截：`/download/evil.pdf → 404`、`/download/..%2F..%2F.env → 404`

### 4. 边界（必须知道）

这一层是**呈现层**，答案来自"本地检索 + 可选的一次模型调用"，**尚未经过五个 Agent 互检**。
接入点已预留：`ask_report.answer_question()` 内的"检索 + 组织答案"换成调 `dispatcher-agent/run_cli.py` 即可，界面与 PDF 版式不用改。

未配置 `DASHSCOPE_API_KEY` 时，答案退化为"原文片段汇总"，报告里明确写"未调用模型"，不冒充推理结论。

### 5. 怎么回滚

```bash
git revert 6673fa2      # V3.1
git revert dcafbe9      # V3
```

`output/`、`inbox/`、`knowledge_base/`、`.venv/` 均在 `.gitignore` 内，回滚不影响本地数据。

---

## V3（2026-11-23）摘要

- `tools/ingest.py` 新增 `ingest_pdfs()`：扫描 `inbox/pdfs/*.pdf` 入库。**此前 `extract_pdf_text()` 是死代码，抓下来的 PDF 从未进入知识库**。
- 扫描件识别：正文 <200 字符，或 ≥3 页且平均每页 <80 字符 → 记入 `failed`，不入库、不假装成功。
- PDF 默认证据等级 `C` 并标"待人工核定"；同行评审论文由人工升级。
- 新增 `tools/probe_search.py`：验证千问 `enable_search` 在原生/兼容协议下的真实返回结构（仅 `urllib`，无 key 不发请求）。
- 环境改为项目 `.venv`，不污染系统全局 Python。

详见 `docs/v3-env-and-pdf-20261123.md`。

---

## 提交约定

1. 每轮实质改动：`git commit` + `git push`，并在本文件登记。
2. 推送失败时如实说明"未推送 + commit 号 + 恢复网络后的一条命令"，不谎称已推送。
3. 每条改动必须能回答四件事：**改了什么、为什么、怎么验证、怎么回滚**。