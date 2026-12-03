# 成人睡眠监测 · 多 Agent 调研体系

> **当前版本 V14（2026-12-03）**：联网搜索 + 千问 enable_search + T1-T4 双标签报告。双击 `启动网页.cmd` 即可使用。

---

## 快速开始

### 1. 启动

```bash
# 双击启动网页.cmd（推荐）
# 或手动：
.venv\Scripts\python.exe tools\web_ui.py --port 8000
```

浏览器打开 `http://127.0.0.1:8000`

### 2. 三种提问模式

| 模式 | 做什么 | 耗时 | 联网 |
|---|---|---|---|
| **行业报告**（默认推荐） | 四方向报告：R&D/Clinics/Administration/Public Communication + 代表岗位 | 30–120s | ✅ Bing 抓取 + 千问联网 |
| **Agent 调研** | 单问题走五 Agent 链路：采集→入库→冻结→生成→校验 | 30–90s | ✅ Bing 抓取 + PubMed + 千问联网 |
| **快速问答** | 只查本地知识库（88 条来源） | 5–15s | ❌ |

### 3. 配置模型 key

项目根目录 `.env`（已配置，不提交 git）：
```
AGENT_API_KEY=sk-sp-...
AGENT_BASE_URL=https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1
AGENT_MODEL=qwen3.6-flash
```

模型自带 `enable_search` 联网——无需额外配置。自检：`.venv\Scripts\python.exe tools\probe_llm.py`

### 4. 报告特性（V14）

- **双标签证据**：每条结论带 `[来源 | A/B/C | T1-T4]` 标注
- **两级缺口**：⚠️弱证据(T4) vs ❌空白(缺)
- **联网补充**：模型实时搜索 `[联网 | URL | 日期 | 置信度]`
- **叙事结构**：What→Why→So What
- **Markdown 渲染**：标题/加粗/列表在网页正常显示
- **下载 PDF**：报告页一键下载

### 5. 知识库

- 88 条来源（含 15 张岗位卡：RD 6 + CL 5 + AD 2 + PC 2）
- `/kb` 审批台：人工批准后来源冻结入库
- 知识库目录在 `.gitignore` 内，`registry.jsonl` 被覆盖时用 `tools/rebuild_registry.py` 恢复

### 6. 关闭

```bash
# 在终端按 Ctrl+C
# 或直接关终端窗口——不影响磁盘文件和 git
```

---

## 架构（旧版详细说明）

> 以下为 V1-V13 的历史文档，保留供参考。当前最新架构以 `00-架构说明.md` 为准。
>
> **V12（2026-12-02）**：**中文输出 + 历史网页回看 + 一份根目录 key**。答案以中文要点为主，英文原文折叠可查（无 key 时机翻，有 key 时模型中文回答）；历史点进去是网页结果页，不再是裸 Markdown；五个 Agent 统一读取根目录 `.env`，配一次 key 全链路生效。本地检索加相关性闸门（至少命中 2 个主题词），不再把 CPAP 论文硬凑成「睡眠行业调研」。单测 89 → 96。详见 `docs/v12-chinese-output-history-web-20261202.md`。
>
> **V11（2026-12-01）**：**中文优先 + 历史检索 + 界面重做**。中文问题会先把术语映射成英文检索词（报告标题仍保留原问题）；每次提问写入 `output/history.jsonl`，首页「历史提问」可搜索、回看、下载；网页按 unslop 设计规范重做（ink 中性色、单青绿强调、证据等级点）。同时清理了旧运行产物与 V1 旧知识库，本地模式改读五 Agent 知识库。单测 81 → 89。详见 `docs/v11-chinese-history-ui-20261201.md`。
>
> **V10（2026-12-01）**：修实跑暴露的问题 —— 调度**只冻结本轮新采来源**（此前会冻结上一轮遗留条目，导致报告跑题）；采集与入库按 **URL/PMID 去重**（此前同一篇论文会有多个编号）；报告按 URL 合并重复证据并按主题过滤跑题来源；摘要从结构化标签开始截、按词边界省略；规则预检显式标注 `independent=false`；空库时生成 Agent 自检返回失败。单测 71 → 81。详见 `docs/v10-runtime-fixes-20261201.md`。
>
> **V9（2026-12-01）**：把**人工闸门搬到网页** —— 新增 `/kb` 审批页：staging 条目上直接「批准冻结」（批准人必填），也可归档；批准后 registry 变成 `frozen + approved_by + 版本+1`。网页不直接改文件，所有写操作都走 `knowledge-agent/run_cli.py`；非法 source_id 直接拦。单测 66 → 71（新增网页层 5 个）。详见 `docs/v9-approval-ui-20261201.md`。
>
> **V8（2026-11-30）**：补上"密钥到底怎么解决"的答案 —— 新增 `tools/probe_llm.py`（端点自检，密钥打码，无 key 时给出三条合法路径：百炼额度 / 本机 Ollama / 规则模式），并把"校验驳回自动回退一次"从模型模式补到脚本链路（`--precheck --json` + `--draft --exclude` + pipeline 回退）。单测 63 → 66。详见 `docs/v8-rollback-llm-probe-20261130.md`。
>
> **V7（2026-11-30）**：**没有 API key 也能跑通整条链**。新增四个脚本模式：采集 `--harvest`（真实检索+抓原文+落来源卡，PubMed 走 E-utilities 并识别反爬墙）、知识库 `--ingest` / `--freeze --by`、生成 `--draft`（规则模板，明确标注未调用模型）、调度 `--pipeline`（串起四段+校验+PDF）。网页首页加了「五 Agent 链路」开关。单测 52 → 63。详见 `docs/v7-pipeline-web-20261130.md`。
>
> **V6（2026-11-23）**：补上知识库 Agent —— 五个 Agent **全部可运行**。`knowledge-agent/`（8 工具）实现 staging/frozen/archive 两分法、`registry.jsonl` 账本与**人工冻结闸门**：`approved_by` 为空或写成"待定/TODO"一律拒绝，冻结后 `frozen/` 只读。调度已能真实调用知识库。五个 Agent 共 52 个单测全过。详见 `docs/v6-knowledge-agent-20261123.md`。
>
> **V5（2026-11-23）**：补上「生成 + 调度」——`generator-agent/`（5 工具，双源强制、证据索引带 A/B/C）、`dispatcher-agent/`（7 工具，subprocess 隔离、审计日志、校验驳回自动回退一次）。四个 Agent 共 32 个单测全过；调度已能真实调用采集并落审计。知识库 Agent 尚未实现，`run_knowledge` 会如实报「入口不存在」。详见 `docs/v5-generator-dispatcher-20261123.md`。
>
> **V4（2026-11-23）**：多 Agent 运行时起步 —— `shared-core/` 公共内核 + `tools/sync_core.py` 同步机制 + `research-collector-agent/`（采集，5 工具，free/qwen 双后端）+ `verify-agent/`（校验，4 工具 + 规则预检 + 红队四例）。两者自检与测试均离线通过；`qwen` 后端与模型判定因无密钥**未实测**。详见 `docs/v4-agents-collector-verify-20261123.md`。
>
> **V2 修复版（2026-11-17）**：完成资料真实性修复、去重、真实采集工具、证据核验、知识库更新和报告生成。self_check.py 全 PASS。详见 `docs/v2-gap-report.md` 和 `docs/v1-changelog.md`。
>
> **V3.1（2026-11-23）**：补上"最后一公里" —— 问一句 → 本地检索出带 `[Sxxx]` 引用的答案 → 导出 PDF → 网页里点按钮下载。新增 `tools/ask_report.py`（问答+报告）、`tools/report_pdf.py`（Markdown→PDF，中文字体）、`tools/web_ui.py`（本地网页窗口，仅监听 127.0.0.1）。详见 `docs/v3.1-ask-report-ui-20261123.md`。
>
> **V3（2026-11-23）**：打通 PDF 入库 —— `tools/ingest.py` 新增 `ingest_pdfs()`，`inbox/pdfs/` 下的论文/手册现在会真正进入知识库（此前只定义、从未调用）；扫描件自动拒收并记入 `failed`。另加 `tools/probe_search.py` 验证千问联网返回结构，并改用 `.venv` 隔离环境。详见 `docs/v3-env-and-pdf-20261123.md`。
>
> **V1 骨架**：搭好流程与目录，支持本地材料 + 联网调研。可通过 `config/project.json` 的 `web_enabled` 控制是否联网。

## 用途

让一组按角色分工的子智能体，在**主会话总控**下，按 `RUNBOOK.md` 的顺序完成：

1. 资料收集与入库（`source-collector`）
2. 分方向主题研究（`topic-researcher`）
3. 证据核验（`evidence-verifier`）
4. 知识库主题页更新（`knowledge-curator`）
5. 报告撰写（`report-writer`）

子智能体之间**不互相调用**，全部通过 `runs/<run_id>/` 下的交接文件传递结果。

## 启动方式

1. 准备环境
   - Python 3.10+
   - 依赖：`pypdf`（PDF 文本提取）、标准库即可（冒烟阶段不引入向量检索）
   - 建议用虚拟环境：`python -m venv .venv`，然后 `.venv\Scripts\python.exe -m pip install -r requirements.txt`
2. 填写配置
   - 编辑 `config/project.json`，把 `TODO` 字段按你的项目决定填入（区域、截止日期、模型等）
   - 详细说明见 `config/README.md`
3. 导入资料
   - 把会议纪要放进 `inbox/notes/`，PDF 放进 `inbox/pdfs/`（`tools/ingest.py` 会自动抽文本；扫描件会被拒收并记入 `failed`）
   - 在 `inbox/links.md` 里登记 URL
   - 联网开关：`config/project.json` 的 `web_enabled`（默认 `false`，设为 `true` 后 source-collector 可联网抓取）
4. 启动任务
   - 在主会话中告诉 Qwen Code：“按 RUNBOOK.md 跑一次 run”
   - 主会话会：建 `runs/<run_id>/` → 依次委派 5 个子智能体 → 在人工确认点停下
5. 查看结果
   - 报告：`output/`（终稿）与 `runs/<run_id>/04_report.md`（草稿）
   - 知识库：`knowledge_base/`
   - 运行记录：`runs/<run_id>/status.json`、`role_log.jsonl`

## 流程与交接

详见 `RUNBOOK.md`。每个阶段的输入/输出文件：

| 阶段 | 输入 | 输出 |
| --- | --- | --- |
| 收集 | `inbox/`、`config/project.json` | `runs/<id>/01_collection.json`、`knowledge_base/sources/*`、`cards/*`、`registry.jsonl` |
| 研究 | 上一步 + 知识库 | `runs/<id>/02_research/<direction>.json` |
| 核验 | 上一步 + 原件 | `runs/<id>/03_verification.json` |
| 知识库更新 | 上一步 | `runs/<id>/05_kb_update.md`、`knowledge_base/topics/*` |
| 报告 | 上一步 | `runs/<id>/04_report.md`、`output/*` |

## 人工参与点

每个阶段交接时都会暂停并询问用户决定：

- **启动前**：确认 `config/project.json` 中的 `TODO` 字段已填完
- **阶段一后**：确认收集结果，决定是否启用联网搜索补充资料
- **阶段二后**：查看覆盖度汇总，决定是否补充资料或进入下一阶段
- **阶段三后**：查看核验结果，决定如何处理证据不足的条目
- **阶段四后**：确认知识库更新内容
- **阶段五后**：审阅报告草稿，决定是否确认或修改

用户也可以随时在 `docs/decisions.md` 记录决策。

## 结果位置

- 正式报告：`output/<run_id>_report.md`
- 知识库主题页：`knowledge_base/topics/`
- 来源登记：`knowledge_base/registry.jsonl`
- 每次运行记录：`runs/<run_id>/`

## 多 Agent 运行时（V5，进行中）

| Agent | 目录 | 工具数 | 状态 |
|---|---|---|---|
| 采集 | `research-collector-agent/` | 5 | 自检通过；`free` 后端已真实命中 PubMed |
| 校验 | `verify-agent/` | 4 | 自检通过；规则预检 + 红队四例 4/4 |
| 生成 | `generator-agent/` | 5 | 自检通过；双源缺失时拒绝生成；证据索引带 A/B/C |
| 调度 | `dispatcher-agent/` | 7 | 自检通过；真实调用采集成功并落审计；驳回自动回退一次 |
| 知识库 | `knowledge-agent/` | 8 | 自检通过；两分法 + 人工冻结闸门；`approved_by` 为空即拒绝 |

公共内核在 `shared-core/`，改完执行 `python tools/sync_core.py`；`--check` 能发现副本被手改漂移。

```bash
python tools/sync_core.py --check
cd research-collector-agent && python run_cli.py --check
cd verify-agent && python run_cli.py --check && python run_cli.py --precheck
cd generator-agent && python run_cli.py --check   # 空库时会 FAIL：需先跑一次 --pipeline 生成基线
cd dispatcher-agent && python run_cli.py --check
cd knowledge-agent && python run_cli.py --check
cd knowledge-agent && python run_cli.py --task "把 SRC007 冻结进基线库，批准人：张三"
cd dispatcher-agent && python run_cli.py --task "调研成人睡眠监测行业"
```

每个 Agent 目录都是自包含的（有自己的 `agent/`、`.env.example`、`requirements.txt`、`run_cli.py`），可以单独拷走运行。

## 已知限制（V1）

- 联网默认关闭（`web_enabled: false`），需手动打开
- 图片附件只登记不解析（不做 OCR）
- 会议纪要标 `evidence_level: C`、`notes: 会议纪要，未独立核实`，只能当企业自述/线索
- 不写自动验收脚本，由用户人工检查

## V2 修复版新增

### 新工具
| 工具 | 功能 |
|------|------|
| `tools/fetch_sources.py` | 资料采集：读 registry 中 pending 来源，用 urllib 抓取，支持 Wikipedia REST API |
| `tools/self_check.py` | 自检：检查唯一真实来源数、每方向数、类型数、整理卡 TODO、运行产物等 |
| `tools/evidence_verifier_v2.py` | 真核验：从主题页提取 claims，用关键词+SequenceMatcher 对照原件核验 |
| `tools/kb_updater.py` | 幂等更新：归档旧版→删旧核验段→写新核验状态表格 |
| `tools/update_cards.py` | 批量更新整理卡，消除 TODO，填入摘要/关键观点/支持片段/核验状态 |
| `tools/supplement_collector.py` | 补充收集：分析缺口 + `--fetch` 调用 fetch_sources |
| `tools/ingest.py` | 入库：`inbox/notes/*.md` + **`inbox/pdfs/*.pdf`**（V3 起，pypdf 抽文本、扫描件拒收） |
| `tools/probe_search.py` | 探针：验证千问 `enable_search` 在两条协议下的真实返回结构（需 `DASHSCOPE_API_KEY`） |
| `tools/probe_llm.py` | 探针：模型端点自检（百炼 / Ollama / 任意 OpenAI 兼容），密钥打码，无 key 时给合法路径 |
| `tools/ask_report.py` | 问答：问题 → 本地检索证据 → 答案 → `output/<时间戳>_report.md/.pdf` |
| `tools/report_pdf.py` | 排版：Markdown 报告转 PDF（自动找中文字体，可用 `REPORT_FONT` 指定） |
| `tools/web_ui.py` | 网页窗口：提问、看答案与证据表、下载 PDF；另有 `/kb` 审批页（批准冻结 / 归档） |

## 快速演示：问一句，下载 PDF

```bash
# 1) 建库（把真实 PDF 放进 inbox/pdfs/ 后）
.venv\Scripts\python.exe tools/ingest.py --run-id demo

# 2) 命令行版（中文可直接提问，常见术语会自动转成英文检索词）
.venv\Scripts\python.exe tools/ask_report.py "CPAP 依从性与心血管结局"

# 3) 网页窗口版（浏览器打开 http://127.0.0.1:8000）
.venv\Scripts\python.exe tools/web_ui.py
# 首页「历史提问」可搜索、回看、下载；每次提问写入 output/history.jsonl

# 4) 五 Agent 链路（无 key 也能跑：真实检索 + 规则出稿 + 规则预检 + PDF）
cd dispatcher-agent
..\..\.venv\Scripts\python.exe run_cli.py --pipeline "CPAP adherence cardiovascular outcomes" --approve 张三 --limit 2
```

- 网页首页勾选「五 Agent 链路」并填批准人，就走调度统管的完整链路；批准人留空会被人工闸门拦下。
- 未配置 `DASHSCOPE_API_KEY` 时，两类模式都会明确写"未调用模型"，不会假装是推理结论。
- PDF 页眉固定为项目名，正文含结论、证据清单表、逐条溯源与方法限制四节。

## 模型接入：三条合法路径

**只需要在项目根目录放一份 `.env`**，五个 Agent 和网页都会读取它（Agent 自己目录的 `.env` 可覆盖根配置）：

```bash
copy .env.example .env
# 编辑 .env，填 AGENT_API_KEY=sk-...
.venv\Scripts\python.exe tools/probe_llm.py     # 先自检端点，再启动网页
```

| 方案 | 成本 | 配置 |
|---|---|---|
| 阿里云百炼新用户额度 | 额度内 0 元 | 根目录 `.env` 写 `AGENT_API_KEY=sk-...`（`AGENT_BASE_URL` 默认就是百炼兼容地址） |
| QwenCloud Token Plan（`sk-sp-...`） | 按套餐 | `AGENT_BASE_URL=https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1`、`AGENT_MODEL=qwen3.6-flash`；不能用普通百炼 `compatible-mode` 地址 |
| 本机 Ollama + Qwen2.5 | 免费、可离线 | `ollama pull qwen2.5:7b`；`AGENT_BASE_URL=http://127.0.0.1:11434/v1`、`AGENT_API_KEY=ollama`、`AGENT_MODEL=qwen2.5:7b` |
| 规则模式 | 0 元 | 不配任何 key，报告标注"未调用模型" |

配好 key 后重启网页：`.venv\Scripts\python.exe tools/web_ui.py`。首页「当前模式」会从「规则模式」变成「已配置 key」；是否真的可用以 `probe_llm.py` 自检为准，401 会自动回退本地汇总。
`.env` 已被 `.gitignore` 排除，不会上传。

> PowerShell 里运行当前目录的程序要加 `.\`，例如 `.\\.venv\\Scripts\\python.exe tools\\probe_llm.py`；直接写 `.venv\\...` 会被当成模块名。
> `probe_llm.py` 返回 HTTP 401 `invalid_api_key` 时，先核对 key 类型与 base URL 是否配对：普通百炼 `sk-` → `https://dashscope.aliyuncs.com/compatible-mode/v1`；Token Plan `sk-sp-` → `https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1`；Coding Plan → `https://coding.dashscope.aliyuncs.com/v1`。拿 AccessKey / 其他平台 key 也会 401。

**不要使用 GitHub 上公开分享的 key**：那是泄露凭据，使用即未授权访问，且可能被中转窃取内容。
也不要复用 Qwen Code 自身的登录凭据——那不是 DashScope API-KEY。

### 搜索替代方案
1. 首选：固定 URL 清单 + `fetch_sources.py` 直链抓取
2. 次选：Wikipedia REST API、PubMed E-utilities、Crossref/OpenAlex
3. 兜底：人工用浏览器保存 HTML/PDF 到 `inbox/`，再由 `batch_ingest.py` 入库
4. 通用搜索只用于发现候选 URL；任何来源必须实际抓取才能计数

### 模拟材料处理
- S027–S032 原文末尾标注「此为模拟...」，已移至 `knowledge_base/simulated_sources/`
- 在 registry 中标记 `excluded: true, type: simulated_material`
- 不计入统计，不再当真实来源引用
- 报告和主题页中不包含模拟材料内容

### 停止条件
- 抓取失败写入 `pending_sources.md`，不无限重试（最多 2 次重试，30s 超时）
- 达到 `limits.*` 上限 → 保存已有结果，标 `status: partial`
- 工具不可用 → 记入 `status.json` 的 `reason`
- `self_check.py` FAIL → 停下说明，不带病继续
