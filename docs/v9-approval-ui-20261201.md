# V9 变更说明：人工闸门搬到网页（审批界面）

- 日期：2026-12-01
- 版本：`v9-approval-ui`
- 前置：V8（端点自检 + 驳回回退）
- 不需要任何 API key

---

## 1. 为什么做这一块

上一轮审计结论是：功能完整，但**人工闸门只在命令行**——老师最看重的"staging → frozen 必须有人批准"，
演示时只能敲 `run_cli.py --freeze SRC001 --by 张三`，看不出"门"在哪。

这一轮把它搬到一个能点的界面：`/kb`。

---

## 2. 改了什么

| 路径 | 类型 | 内容 |
|---|---|---|
| `knowledge-agent/run_cli.py` | 修改 | 新增 `--archive SRCxxx`（与 `--freeze` 对称的脚本入口） |
| `tools/web_ui.py` | 修改 | 新增 `GET /kb`、`POST /kb/freeze`、`POST /kb/archive`；首页加入口 |
| `tools/tests/test_web_ui.py` | 新增 | 5 个单测：文件名白名单、registry 容错、staging 行带冻结表单 |

### 2.1 审批页 `/kb`

- 按状态排序展示：staging 在前，frozen 次之，archived 最后；
- 每行显示 `source_id / 标题 / 证据等级 / 状态 / 版本`；
- **staging 行**才有「批准冻结」表单（必填批准人）；
- staging 与 frozen 都有「归档」按钮；
- 顶部显示状态统计（如 `frozen 1，staging 2`）。

### 2.2 安全与一致性

- 网页**不直接改文件**：所有写操作都 `subprocess` 调 `knowledge-agent/run_cli.py`，
  复用已经测过的 `freeze()` / `archive()`，闸门逻辑只有一份。
- `source_id` 先用 `^SRC\d{3}$` 校验，非法直接 400（`../../.env` 这类会被拦）。
- 子进程注入 `PYTHONIOENCODING=utf-8`，避免中文报错变乱码。
- 失败时把下游原话贴在页面上（例如"需要人工批准…"），不吞错误。

---

## 3. 实测（冒烟六步）

```
registry 条目: 5 | staging: ['SRC004', 'SRC005']
GET /kb: 200 | 含标题: True | 含目标: True
空批准人: 400 | 被拒: True
填批准人: 200 | 成功: True
registry 回读: frozen 王五 v2
重复冻结: 400 | 被拒: True
归档: 200 | 成功: True
非法编号: 400 | 拦截: True
```

关键点：**空批准人确实被拒**，填了批准人后 registry 真的变成 `frozen / 王五 / v2`；
对同一 `source_id` 再冻结被拒（只有 staging 能冻结）；归档可用；路径注入被拦。

---

## 4. 测试

| 套件 | 用例 |
|---|---|
| 采集 / 校验 / 生成 / 调度 / 知识库 | 8 + 8 + 13 + 17 + 20 |
| 网页层（新增） | 5 |
| **合计** | **71 全过** |

网页层 5 个用例覆盖：报告文件名白名单（含 `../` 与 `..%2F`）、registry 缺失与坏行容错、
staging 行渲染出冻结表单且 frozen 行不渲染。

---

## 5. 边界

| 项目 | 现状 |
|---|---|
| 鉴权 | 无。只监听 `127.0.0.1`，本机演示用 |
| 批准人身份 | 只是一个字符串，没有账号体系；"谁批准"靠使用者如实填写 |
| 驳回理由 | 归档时没有填写理由的字段（registry 里只留状态与版本） |
| 真实模型 | 仍未接入；审批页与模型无关，不受影响 |

---

## 6. 怎么用

```bash
.venv\Scripts\python.exe tools/web_ui.py
# 浏览器打开 http://127.0.0.1:8000 ，点「进入审批页」
```

或直接命令行：

```bash
cd knowledge-agent
..\..\.venv\Scripts\python.exe run_cli.py --freeze SRC001 --by 张三
..\..\.venv\Scripts\python.exe run_cli.py --archive SRC002
```

---

## 7. 回滚

```bash
git revert <本次提交哈希>
```

影响：`tools/web_ui.py`、`knowledge-agent/run_cli.py`、`tools/tests/` 与文档；
运行数据（`knowledge_base/`、`output/`）均在 `.gitignore`。