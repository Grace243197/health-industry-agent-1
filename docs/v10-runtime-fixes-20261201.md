# V10 · 实跑暴露的问题修复（2026-12-01）

> 触发：在 `ed2eb56` 上真跑 `--pipeline` 后发现三个实质问题（冻结到上一轮来源、同一论文重复入库、规则预检自我验证），另有两处呈现问题（摘要截断、空库自检假 OK）。本轮全部修复并补单测。

## 1. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `research-collector-agent/agent/harvest.py` | 修改 | ① 采集前按 URL/PMID 比对已有来源卡，重复不再新建编号；② PubMed 摘要从 `BACKGROUND/OBJECTIVE/...` 开始截，避免 4000 字被作者/协作组占满；③ 正文 <200 字符的元数据页判失败，不入库 |
| `research-collector-agent/run_cli.py` | 修改 | `--harvest` 新增 `--json`（供调度解析本轮来源编号）；人类可读输出增加重复跳过统计 |
| `research-collector-agent/agent/search/free.py` | 修改 | PubMed 显式 `sort=relevance`；PubMed / Europe PMC / OpenAlex 结果按 PMID/DOI 跨后端去重 |
| `knowledge-agent/agent/knowledge.py` | 修改 | 新增 `find_by_url()`；入库时同一 URL（换编号）直接拒绝，堵住二次重复 |
| `generator-agent/agent/draft.py` | 修改 | ① 硬换行后的短行（如 `outcomes.`）不再被 `<20 字符` 过滤丢弃；② 片段按词边界截断并加 `…`；③ 去掉 `METHODS:/STUDY SELECTION:` 等段落标签；④ 按 URL/PMID 合并报告里的重复证据；⑤ 按主题词过滤跑题来源（相关性不足时宁可不删） |
| `generator-agent/run_cli.py` | 修改 | `--check` 在双源检查未通过时输出 `[FAIL]` 并返回 1，不再打印"自检通过" |
| `verify-agent/precheck.py` | 修改 | 预检结果新增 `method: rule_overlap`、`independent: false`，报告注明"同文摘抄必然接近 100%" |
| `verify-agent/run_cli.py` | 修改 | 命令行提示改为"规则抽检，不是独立复核" |
| `dispatcher-agent/pipeline.py` | 修改 | `_first_staging_id(only_ids=...)` 只冻结**本轮新采**的来源；无新增时跳过冻结并复用基线；采集用 `--json` 拿编号；结果新增 `new_source_ids / duplicates / notes` |
| `dispatcher-agent/run_cli.py` | 修改 | 打印本轮来源、重复跳过与"规则抽检"说明 |
| 六个测试文件 | 修改 | 新增 10 个单测（71 → 81） |

## 2. 为什么

真跑同一条 query 时，调度冻结的是**上一轮**遗留的 SRC005（减重手术方向），报告因此跑题；registry 里 `SRC001=SRC003=SRC006` 是同一 PMID，报告把同一篇论文当多条独立证据；`--precheck` 的 claim 直接摘自原文，coverage 恒 1.0，看起来"校验通过"其实没有独立复核。这三条决定了"链路跑通"与"结论可信"不是一回事。

## 3. 怎么验证

```bash
# 单测：10+9+17+19+21+5 = 81 全过
cd research-collector-agent && ..\..\.venv\Scripts\python.exe -m unittest discover -s tests -q
cd ..\verify-agent        && ..\..\.venv\Scripts\python.exe -m unittest discover -s tests -q
cd ..\generator-agent     && ..\..\.venv\Scripts\python.exe -m unittest discover -s tests -q
cd ..\dispatcher-agent    && ..\..\.venv\Scripts\python.exe -m unittest discover -s tests -q
cd ..\knowledge-agent     && ..\..\.venv\Scripts\python.exe -m unittest discover -s tests -q
cd ..\tools               && ..\..\.venv\Scripts\python.exe -m unittest discover -s tests -q
```

端到端（干净目录，无历史 KB）：

```bash
cd dispatcher-agent
..\..\.venv\Scripts\python.exe run_cli.py --pipeline "CPAP adherence cardiovascular outcomes" --approve 张三 --limit 2
```

实测结果：

- 第一次：`collect/ingest/freeze/draft/verify/pdf` 六段 OK；`本轮来源：SRC001、SRC002`；报告片段为 `For qualitative and individual participant data...cardiovascular outcomes...`（不再出现作者名单或 `health METHODS:`）。
- 第二次同 query：`采集阶段 URL/PMID 重复跳过 2 条`；`本轮无新增来源，冻结步骤跳过并复用已有基线`；registry 仍为 `records 2 / unique urls 2 / dups []`。
- 空库自检：`generator-agent/run_cli.py --check` 打印 `[FAIL] 双源检查未通过`，退出码非零。

## 4. 怎么回滚

本轮只改代码与测试，运行产物都在 `.gitignore` 内、未进仓库。回滚：

```bash
git revert <本轮 commit>
```

或单独恢复某文件：`git checkout <上一版本> -- <path>`。

## 5. 边界（仍未解决）

- **规则预检不是独立复核**：本轮只把标签改诚实（`independent=false`），真正的双 Agent 互检仍需接模型；报告里"未调用模型"必须保留。
- 相关性是关键词匹配，不是语义判断；当没有任何来源达到 2 个主题词时会**保留全部**，避免误删同义词命中的有效来源。
- 去重键是 URL/PMID/DOI；同一论文的出版社页面与 PubMed 页面仍可能被当成两条。
- 本轮之前采集的旧卡片可能没有摘要（4000 字被作者名单占满）；这些卡片不会被自动改写，需要删掉对应 `sources/SRCxxx.md` 与 registry 条目后重新采集。

## 6. 关于 API key

仓库里**没有存任何 key**：`config/*.json` 与各 Agent 的 `.env.example` 只有字段名，代码在未配置时走规则模式，并在报告里写"未调用模型"。本轮修复不改变这一点；要接真实模型，按 README「模型接入：三条合法路径」放 `.env`，再跑 `tools/probe_llm.py` 自检。