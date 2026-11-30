# V8 变更说明：密钥问题的结论 + 驳回回退 + 模型端点自检

- 日期：2026-11-30
- 版本：`v8-rollback-llm-probe`
- 前置：V7（无 key 链路 + 网页接入）

---

## 1. 密钥：查清了，三条合法路径

### 1.1 本机实测

| 检查 | 结果 |
|---|---|
| `DASHSCOPE_API_KEY` | 未配置 |
| `AGENT_API_KEY` / `OPENAI_API_KEY` / `OPENAI_BASE_URL` | 未配置 |
| 项目内 `.env`（三处候选） | 都不存在 |
| `config/project.json` 的 `api_key_env` | `BAILIAN_TOKEN_PLAN_API_KEY`，同样未设置 |
| 本机 Ollama | 未安装，11434 无响应 |

### 1.2 两个"不能"

**不能用 Qwen Code 正在用的凭据。** Qwen Code 走的是登录态，不是可给脚本调用的 DashScope API-KEY；
去读取/复制它的配置目录里的凭据，属于凭据滥用，也违反服务条款。这条不做。

**不能用 GitHub 上"免费分享"的 key。** 那是泄露凭据：使用即未授权访问；绝大多数已被撤销或限流；
更糟的是可能绑定第三方中转端点，把 prompt 与抓取内容全发出去。这条也不做。

### 1.3 三条合法路径

| 方案 | 成本 | 配置 |
|---|---|---|
| 百炼新用户免费额度 | 额度内 0 元 | 控制台建 API-KEY → `.env` 写 `AGENT_API_KEY=` |
| 本机 Ollama + Qwen2.5 | 完全免费、可离线 | `ollama pull qwen2.5:7b`；`AGENT_BASE_URL=http://127.0.0.1:11434/v1`、`AGENT_API_KEY=ollama`、`AGENT_MODEL=qwen2.5:7b` |
| 规则模式（现状） | 0 元 | 已在跑，报告标注"未调用模型" |

第二种不需要改任何代码——`shared-core/model.py` 本来就只要求"OpenAI 兼容端点 + 非空 key"。

---

## 2. 新增 `tools/probe_llm.py`：先自检再接线

填 key 之前先跑一次，避免"填了发现不通、还以为代码坏了"：

```bash
python tools/probe_llm.py                 # 用 .env / 环境变量
python tools/probe_llm.py --list-models   # 只拉模型列表
python tools/probe_llm.py --base-url http://127.0.0.1:11434/v1 --api-key ollama --model qwen2.5:7b
```

- 只发一次 `max_tokens=16` 的最小请求；
- 按状态码给结论：401/403 = 密钥无效，404 = 端点或模型名错，连接失败 = 端点不可达；
- **密钥只显示打码形式**，不打印原文；
- 无密钥时打印三条合法路径并以退出码 2 结束。

实测（本机无 key）：

```
端点     : https://dashscope.aliyuncs.com/compatible-mode/v1
模型     : qwen-plus
密钥     : (未配置)
未找到密钥。三条合法路径：...
```

---

## 3. 驳回回退：从"只有模型模式有"补到脚本链路

老师要求"校验驳回自动回退一次"。之前只有模型模式的 `after_tools` 钩子实现，脚本链路没有。
本轮补齐：

```
出稿 → 预检（--json） → 有 contradicted？
                          ├── 是 → 排除这些 source_id 重写 → 再预检 → 仍驳回则停并交还疑点
                          └── 否 → 导出 PDF
```

配套改动：

| 文件 | 改动 |
|---|---|
| `verify-agent/run_cli.py` | `--precheck --json` 输出机器可读结果 |
| `generator-agent/agent/draft.py` | `draft_report(..., exclude=[...])` |
| `generator-agent/run_cli.py` | `--draft --exclude SRC001,SRC002` |
| `dispatcher-agent/pipeline.py` | `_plan_rollback()` / `_count_verdicts()`，并在链路里执行"回退一次" |

**必须说清的限制**：规则模式下 claim 是从原文里摘的，数字天然对得上，
所以 `contradicted` 几乎不会出现——回退分支主要靠**单测**验证决策逻辑，
真实触发要等模型模式（模型可能写出与原文不符的话）。

---

## 4. 实测

| 检查 | 结果 |
|---|---|
| 五套单测 | 8 + 8 + 13 + 17 + 20 = **66 全过** |
| 链路复跑 | `collect/ingest/freeze/draft/verify/pdf` 六段全 OK，`预检分布 {'verified': 2}` |
| `probe_llm`（无 key） | 正确提示三条路径，退出码 2 |

新增用例：
- 生成 `--exclude`：排除后报告里不再出现该来源（`test_exclude_drops_rejected_source`）
- 调度 `_plan_rollback`：只挑 `contradicted` 的 source_id；空结果不触发
- 调度 `_count_verdicts`：四值计数

---

## 5. 下一步（需要你决策）

1. **有 key 后**：`probe_llm` 自检 → 把同一问题分别跑规则模式与模型模式 → 对比报告质量，这就是答辩里"为什么需要模型/为什么需要多 Agent"的证据。
2. **没 key 也能做**：审批界面（网页里把 staging 条目点"批准/驳回"，落到 `approved_by`）。
3. **没 key 也能做**：把 `ask_report` 的轻量模式也接上"双源强制"，避免轻量模式绕过证据纪律。

---

## 6. 回滚

```bash
git revert <本次提交哈希>
```

影响：`tools/probe_llm.py`（新增）、`verify-agent/run_cli.py`、`generator-agent/{agent/draft.py,run_cli.py}`、
`dispatcher-agent/pipeline.py` 与文档。运行产物均在 `.gitignore`。