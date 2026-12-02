# V12 · 中文输出、历史网页回看与根目录 key（2026-12-02）

> 针对实际使用截图修三件事：① 答案不再整段英文，中文为主、英文原文可展开；② 历史点进去是网页结果页，不再是裸 Markdown；③ 只维护一份根目录 `.env`，配好 key 后网页和五个 Agent 一起生效。

## 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `tools/translate.py` | 新增 | 机翻组件：MyMemory 免费接口 + Google 公共端点兜底，`output/translation_cache.json` 缓存；失败返回空并由调用方回退英文 |
| `tools/ask_report.py` | 修改 | ① 证据自动补 `text_zh`；② 本地模式要求同时命中 ≥2 个主题词，避免「睡眠行业调研」硬匹配 CPAP；③ 结果写 `output/<时间戳>_result.json` 快照；④ 报告表格改为「中文要点（机翻）」+ 逐条英文原文；⑤ 五 Agent 链路也用中文要点重建展示报告与 PDF |
| `tools/web_ui.py` | 修改 | 历史条目链接改为 `/report/<时间戳>`，渲染网页结果页；证据表中文为主、`<details>` 展开英文原文；新增 `load_report()` 快照/旧 Markdown 兼容 |
| `shared-core/config.py` + 五个 Agent 副本 | 修改 | 统一读取项目根目录 `.env`，Agent 自己的 `.env` 可覆盖；配一次 key 全链路生效 |
| `.env.example` | 新增 | 根目录 key 模板（百炼 / Ollama 两种写法） |
| `research-collector-agent/agent/search/free.py` | 修改 | OpenAlex 只收 DOI 条目，元数据页不再当来源 |
| `tools/tests/test_history.py` | 修改 | 新增跑题拒绝、快照回看、旧 Markdown 回看、历史链接、历史返回按钮测试 |

## 2. 为什么

截图里两个问题很具体：

- 「睡眠行业调研」只命中 `sleep` 一个词，却把 CPAP 心血管论文当成行业调研；答案还是整段英文，无法直接读。
- 历史点击打开 `/download/*.md`，浏览器显示原始 Markdown，没有“问题 + 答案 + 证据”的页面结构。

## 3. 中文怎么来

- 无 key：`tools/translate.py` 调 MyMemory 免费接口做机翻，中文要点在前，英文原文放在「英文原文」折叠块；界面与报告都标「机翻，仅供理解；引用以英文原文为准」。
- 有 key：模型直接中文回答（`write_answer` 提示词已要求中文），机翻只作为证据展示的辅助。
- 翻译失败：自动回退英文，不假装翻译成功；报告里仍保留英文原文。

## 4. 相关性闸门

本地检索现在按主题词覆盖度排序，并要求至少命中 2 个不同主题词（单词查询则 1 个）：

```text
"睡眠行业调研"  -> sleep + industry，CPAP 论文只有 sleep -> 0 条，明确提示“没有足够相关的原文”
"CPAP 依从性"   -> cpap + adherence -> 2 个来源、4 条片段
```

宁可不答，也不拿泛词硬凑。

## 5. 历史网页回看

- 每次成功生成报告写两个文件：
  - `output/<时间戳>_report.md/.pdf`：可下载的报告
  - `output/<时间戳>_result.json`：问题、答案、证据、模式、检索词的快照
- 首页历史链接 → `/report/<时间戳>` → 用快照渲染同一个结果页；
- 旧报告没有快照时，从 Markdown 标题、结论段、证据表反推，仍可网页回看；
- 结果页保留「查看 Markdown」按钮，需要原文时仍可打开。

## 6. 为什么没有直接换 Open WebUI / chatbot-ui

2026-12-02 用 GitHub API 核实过候选：

| 项目 | star | 栈 | 结论 |
|---|---:|---|---|
| open-webui/open-webui | 160,002 | Svelte + FastAPI + Docker | 全平台，替换成本高，需 Node/Docker 与账号体系 |
| mckaywrigley/chatbot-ui | 33,306 | Next.js | 需要构建链与 API 路由，和当前零依赖本地演示冲突 |
| assistant-ui/assistant-ui | 13,500 | React 组件库 | 只适合 React 工程，当前是标准库 HTML |
| gradio-app/gradio | 44,216 | Python | 可以做聊天页，但会新增依赖，现有审批页/历史页要重写 |

结论：**不套整套框架**，但复用现成组件——翻译用 MyMemory 公共接口，界面继续用零依赖的 `http.server` + 自写 HTML。这样 `python tools/web_ui.py` 仍然一条命令启动，不需要 Node/Docker。若以后要做多人协作/账号体系，再考虑 Open WebUI。

## 7. 有 key 后怎么加

只需要根目录一份 `.env`：

```bash
copy .env.example .env
# 编辑 .env：
# 普通百炼：AGENT_API_KEY=sk-...
# AGENT_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
# AGENT_MODEL=qwen-plus
#
# QwenCloud Token Plan（key 形如 sk-sp-...）：
# AGENT_BASE_URL=https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1
# AGENT_MODEL=qwen3.6-flash

.venv\Scripts\python.exe tools\probe_llm.py
.venv\Scripts\python.exe tools/web_ui.py --port 8000
```

- 五个 Agent 现在都读根目录 `.env`（`shared-core/config.py`），不用逐个目录再放一份；
- Agent 自己目录的 `.env` 仍可覆盖根配置；
- 网页首页「当前模式」会从「规则模式」变成「已配置 key」；真正可用以 `probe_llm.py` 自检为准，401 会自动回退本地汇总；
- `.env` 在 `.gitignore` 内，不会上传；不要把 key 贴到聊天或仓库。

### 常见报错

| 现象 | 原因 | 处理 |
|---|---|---|
| PowerShell 报「无法加载模块 '.venv'」 | PowerShell 不会把当前目录当命令搜索路径 | 加 `.\`：`.\\.venv\\Scripts\\python.exe tools\\probe_llm.py` |
| `probe_llm.py` 返回 401 `invalid_api_key` | key 类型与 base URL 不配对，或拿的是 AccessKey / 其他平台 key | 普通百炼 `sk-` → `compatible-mode/v1`；Token Plan `sk-sp-` → `https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1`；Coding Plan → `https://coding.dashscope.aliyuncs.com/v1` |
| 网页仍显示「规则模式」 | 改了 `.env` 但没重启网页 | 停掉旧 `web_ui.py`，重新启动 |

## 8. 怎么验证

- 单测：10+9+17+19+21+20 = **96 全过**（含「自检脚本不泄露 key」与 key 格式判断测试）。
- `睡眠行业调研`：本地 0 条命中，返回中文“没有足够相关原文”的说明（不再拿 CPAP 论文冒充）。
- `CPAP 依从性`：中文答案 4 条 / 2 个来源，表格中文在前、英文原文可展开；PDF 中文正常。
- 五 Agent 链路：`CPAP 依从性与心血管结局` 中文答案与 PDF 正常，快照写入 `_result.json`。
- 历史：`/report/20261202-092515` 返回 200，包含「返回历史」「中文要点为机器翻译」「英文原文」。
- 根 `.env`：已配置用户的 Token Plan key（`.gitignore` 排除，不提交、不展示）。
- QwenCloud Token Plan 实测：`token-plan.maas.qianwenaiapi.com` + `qwen3.6-flash` 返回 `pong`；网页真实提问返回中文答案，含 `[SRC001]/[SRC002]` 引用，并主动说明证据缺少具体结果数值。

## 9. 怎么回滚

```bash
git revert <本轮 commit>
```

`output/` 下的历史、快照、翻译缓存都未入库，回滚代码不会删除本机记录。

## 10. 边界

- MyMemory 有免费额度/限流，失败会回退英文；机翻可能损失数字与语气，引用以英文原文为准。
- 相关性闸门是关键词覆盖度，不是语义检索；同义词仍可能漏。
- 历史搜索只匹配问题文本；不搜报告正文。
- 网页仍无鉴权，只监听 127.0.0.1。