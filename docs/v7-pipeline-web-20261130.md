# V7 变更说明：无 key 也能跑通的五 Agent 链路 + 网页接入

- 日期：2026-11-30
- 版本：`v7-pipeline-web`
- 前置：V6（五个 Agent 齐备）
- 内核版本：`20261123.6`（未变）

---

## 0. 先说审计结果

动手前先做了一次全量自检，确认 V3~V6 没有回退：

| 检查 | 结果 |
|---|---|
| `sync_core --check` | 5 个 Agent 指纹一致 |
| 五个 `run_cli.py --check` | 全部 `[OK]`（5/4/5/7/8 个工具） |
| 五套单测 | 52 个全过 |
| PDF 导出 | 1 页，中文可读回，8686 字节 |
| 仓库 | 工作区干净，本地 = `22acd6d`（远端上次确认同） |

审计结论：前几轮任务**功能完整**，但有一个关键缺口——
**没 key 时链路跑不动**，因为模型模式下采集不会写来源卡、生成不会出稿。本轮就是补这个。

---

## 1. 新增：四个"脚本模式"

原则：脚本模式与模型模式**产物结构一致**，只是把"模型决策"换成"确定性流程"。
所有脚本模式都明确标注、不冒充模型结论。

| 模式 | 位置 | 做什么 |
|---|---|---|
| `--harvest "查询" --limit N` | 采集 | 检索 → 抓原文 → 按来源卡七字段落盘 |
| `--ingest` | 知识库 | 把采集目录下所有来源卡预处理进 staging（重复自动跳过） |
| `--freeze SRCxxx --by 张三` | 知识库 | 人工闸门的命令行入口，`--by` 为空仍会被拒 |
| `--draft "主题" --limit N` | 生成 | 规则模板出稿：选原文要点 + 证据索引 + 局限 |
| `--pipeline "主题" --approve 张三` | 调度 | 串起上面四段 + 校验预检 + PDF |

**人工闸门没有被绕过**：`--pipeline` 不传 `--approve` 就跳过冻结，
随后生成 Agent 的双源强制会拒绝出稿——这是设计好的行为，不是 bug。

---

## 2. 这轮修掉的三个真问题

### 2.1 PubMed 反爬墙被当成原文

第一次 harvest 抓 PubMed，抽到的是：

```
pubmed.ncbi.nlm.nih.gov
Cookies must be enabled
Enable cookies for pubmed.ncbi.nlm.nih.gov and reload this page to continue.
```

如果就这样入库，来源卡里会躺着"Cookies must be enabled"，下游还会把它当证据。

**修法两条**：
1. PubMed 链接改走官方 E-utilities（`efetch.fcgi?rettype=abstract`）取摘要原文；
2. 通用抓取增加反爬墙识别（正文 <200 字符且命中 `cookies must be enabled` / `access denied` / `captcha`）→ 判失败，不入库。

### 2.2 摘录只存 800 字符，把摘要截断在作者单位里

卡片的 `raw_excerpt` 原来截 800 字，PubMed 摘要的标题+作者+单位就占满了，
正文一个字没进来。改成 4000 字符。

### 2.3 规则出稿的"要点"摘到元数据/作者名单

`_snippet` 反复踩坑：先是摘到 `| 字段 | 内容 |`，再是 `1. Sleep Med... doi:`，
再是作者单位 `(3)Universidad Autónoma...`。

**最终写法**（`generator-agent/agent/draft.py`）：
1. 找最内层内容小节（`## 原文摘录` / `## 关键观点` / `Abstract`）；
2. 跳过标题、表格、引用行、`(1)` 开头的单位行；
3. 把硬换行的行拼回段落；
4. 按句切分，挑最长且不含 doi 的一句。

实测现在摘到的是：
`BACKGROUND: Mandibular advancement devices are an alternative to CPAP...`

---

## 3. 网页接入：一个开关切到五 Agent 链路

`tools/web_ui.py` 首页新增：
- 复选框「五 Agent 链路（采集→知识库→生成→校验）」
- 批准人输入框

勾选后走后端 `ask_report.answer_question(pipeline=True, approve=...)`：
调度 `--pipeline` → 生成报告 → 复制到 `output/` → 页面显示要点与证据编号 → 下载 PDF。
批准人留空时，页面会原样显示"冻结被人工闸门拦下"。

---

## 4. 实测

### 4.1 全链路（命令行）

```bash
cd dispatcher-agent
python run_cli.py --pipeline "CPAP adherence cardiovascular outcomes" --approve 张三 --limit 2
```

```
== 链路执行 ==
  [OK] collect
  [OK] ingest
  [OK] freeze
  [OK] draft
  [OK] verify
  [OK] pdf

报告：generator-agent/reports/report_20261130-171628.md
PDF ：generator-agent/reports/report_20261130-171628.pdf
预检分布：{'verified': 2}
```

生成的报告（节选）：

```
> 引用条目：2（frozen 1 / staging 1）
> 生成方式：规则模板（未调用模型）

## 一、结论要点
- This systematic review and meta-analysis aim to compare MAD and CPAP ... [SRC001 | A]
- This review explores the limitations of current OSA management pathways ... [SRC002 | A]

## 证据索引
| 1 | ... | SRC001 | A | knowledge_base/frozen |
| 2 | ... | SRC002 | A | knowledge_base/staging |
```

### 4.2 网页链路模式

```
home: 200 | 含链路开关: True
ask: 200 | 长度: 5268
页面含链路模式标签: True
页面含证据编号: True
有 PDF 下载链接: True 20261130-172007_report.pdf
download: 200 | 是 PDF: True | 字节: 24247
```

### 4.3 测试

新增 11 个针对性用例（采集 3、生成 3、调度 5），总数 52 → **63**：

| Agent | 用例 |
|---|---|
| 采集 | 5 → 8 |
| 校验 | 8 |
| 生成 | 9 → 12 |
| 调度 | 10 → 15 |
| 知识库 | 20 |
| **合计** | **63 全过** |

---

## 5. 边界（必须写清楚）

| 项目 | 现状 |
|---|---|
| 真实模型 | 仍未接入。链路是"规则模式"，报告明确标注未调用模型 |
| 出稿质量 | 规则模板只挑句子，不做推理；接模型后才会有真正的综述能力 |
| 校验深度 | 仍是规则预检（数字+措辞重合度），不是模型 verdict |
| 回退 | `after_tools` 的驳回回退在模型模式可用；脚本链路未实现二次出稿 |
| 浏览器 | 只监听 127.0.0.1，无鉴权，仅供本机演示 |

---

## 6. 回滚

```bash
git revert <本次提交哈希>
```

影响：四个 Agent 的 run_cli 新增脚本模式、`agent/harvest.py`、`agent/draft.py`、
`dispatcher-agent/pipeline.py`、`tools/ask_report.py`、`tools/web_ui.py` 与文档。
运行产物（`reports/`、`output/`、`knowledge_base/`、`claims/`）均在 `.gitignore`。