# V11 · 中文优先、历史检索与界面重做（2026-12-01）

> 本轮做三件事：把界面做成中文输入输出为主；让每次提问可检索、可回看；按 unslop 的设计规范重做网页。同时清掉项目内的旧运行产物与 V1 旧知识库。

## 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `tools/zh_terms.py` | 新增 | 中文术语 → 英文检索词映射（约 45 个睡眠/临床/行业词），只做词级替换，不改写原问题 |
| `tools/ask_report.py` | 修改 | ① 默认把中文问题映射成英文检索词；② 本地模式改为优先检索五 Agent 知识库（frozen/staging），不再依赖 V1 旧库；③ 每次提问写 `output/history.jsonl`；④ 片段按词边界截断 |
| `dispatcher-agent/pipeline.py` | 修改 | 新增 `search_query`：报告标题用原问题，采集用英文检索词；无该参数时行为不变 |
| `dispatcher-agent/run_cli.py` | 修改 | 新增 `--search-query` |
| `tools/web_ui.py` | 重写界面 | 中文优先布局、历史提问 + 搜索栏、结果页、审批页统一视觉；所有页面走同一套 ink 中性色 + 单青绿强调 |
| `generator-agent/agent/draft.py` | 修改 | 报告头注明「证据要点保留原文语言，未做机器翻译」 |
| `tools/tests/test_history.py` | 新增 | 8 个单测：中文映射、历史写入/回填/搜索、首页搜索框 |
| `README.md` / `CHANGELOG.md` | 修改 | 更新到 V11 |

## 2. 为什么

- 素材几乎都是英文，用户直接输入中文时本地检索命中率为 0，PubMed 也会召回不相关结果（实测「CPAP 依从性与心血管结局」未翻译时采到新生儿 CPAP 文献）。
- 之前的「最近报告」只有时间戳文件名，找不到「上次问的是什么」。
- 旧界面是默认蓝按钮 + 多色胶囊标签 + 860px 居中单列，属于典型的 vibecoded 界面；按 unslop 的九轮规范重做，让信息层级和证据等级更清楚。

## 3. 中文检索怎么工作

```python
to_english_query("CPAP 依从性与心血管结局")
# -> "CPAP adherence cardiovascular outcomes"
```

- 只替换术语表里的词，不生成句子、不翻译整段；
- 没命中的中文原样保留，不做猜测；
- 报告标题与历史记录仍保存用户原问题；
- 检索词只影响采集/本地检索，界面会显示「检索词：...」。

## 4. 历史记录

每次成功生成报告后追加一行到 `output/history.jsonl`：

```json
{"time": "2026-12-01T22:57:59", "question": "CPAP 依从性与心血管结局",
 "mode": "pipeline", "used_llm": false, "hits": 2, "sources": 2,
 "source_ids": ["SRC001", "SRC002"], "search_query": "CPAP adherence cardiovascular outcomes",
 "report_md": "20261201-225759_report.md", "report_pdf": "20261201-225759_report.pdf"}
```

- 旧报告没有 jsonl 记录时，首页会从 Markdown 第一行 `# 问题` 反推，自动回填；
- 首页「历史提问」按时间倒序，搜索框按问题文本过滤；
- `output/` 仍在 `.gitignore` 内，历史只留在本机，不随仓库上传。

## 5. 界面方向（unslop）

- **产品**：成人睡眠监测行业调研工具，给课程小组与答辩演示用。
- **性格**：冷静、精确、像夜班实验记录。
- **世界**：睡眠实验室与夜间仪器 → ink 冷灰中性色。
- **亮点**：首页右侧深色「最近一次回答」预览，内容是真实历史，不是假数据。
- **签名**：证据等级点（A 青绿 / B 琥珀 / C 灰），全站统一。

修复的 slop 迹象：默认蓝/绿/紫多色按钮与胶囊标签、860px 窄居中列、无层级的卡片堆叠、原始时间戳文件名、emoji/装饰性元素（本项目原本没有）、`transition-all`。保留一个强调色，主按钮改用 ink 实底；表格、按钮、输入框按 4px 栅格与 8/12/16 圆角分层。

设计方法参考 [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky（CC BY 4.0）。

## 6. 清理范围

删除（均为运行产物，已被 `.gitignore` 忽略）：

- `output/` 旧报告与旧历史
- `generator-agent/reports/`、`verify-agent/{sources,claims,verifications}/`、`dispatcher-agent/audit/`
- `research-collector-agent/sources/`、`knowledge-agent/knowledge_base/`
- V1 遗留的根目录 `knowledge_base/`（只有澜猫手册两条）与 `runs/demo`、`runs/smoke-*`
- 各目录 `__pycache__/`、`traces/`

保留：代码、`docs/`、`inbox/`、交接包 zip、第 10 周汇报 pptx、`config/`、`shared-core/`。

清理后用中文问题重新生成了一份干净示例：KB 2 条（1 frozen / 1 staging）、历史 2 条、PDF 1 份。

## 7. 怎么验证

```bash
# 单测：10+9+17+19+21+13 = 89 全过
cd tools && ..\..\.venv\Scripts\python.exe -m unittest discover -s tests -q

# HTTP
.venv\Scripts\python.exe tools\web_ui.py --port 8000
# GET /、/kb、/health、/?q=CPAP 均 200
# GET /download/<时间戳>_report.pdf 200，非法文件名 404
```

端到端：中文问题 `CPAP 依从性与心血管结局` 自动转成 `CPAP adherence cardiovascular outcomes`，采到成人 CPAP 心血管结局文献；本地模式同问题命中 4 条片段、2 个来源。

## 8. 怎么回滚

```bash
git revert <本轮 commit>
```

历史与报告都在 `output/`（未入库），回滚代码不会影响本机历史文件。

## 9. 边界

- 术语表只覆盖常见睡眠/临床/行业词，冷门中文词仍需用户给英文关键词；
- 规则模式仍不翻译英文原文，界面与报告都明确写「英文原文，未翻译」；
- 历史搜索只匹配问题文本，不搜报告正文；
- 网页无鉴权，只监听 127.0.0.1。