# V13 · 行研知识库迁移与网页模式调整（2026-12-02）

> 把 W3/W2 的历史知识库迁成老师要求的 `Source → Card → Topic → Registry` 结构，补齐到 41 份来源；网页把 Agent 调研设为默认模式，并支持选择模型。

## 1. 知识库迁移结果

```text
knowledge-agent/knowledge_base/
  registry.jsonl        41 条来源
  sources/<SID>/        原始资料 + extracted.md（41 组）
  cards/<SID>.md        41 张整理卡
  topics/               9 个主题页（R&D 2 / Clinics 2 / Admin 2 / Public 2 / 跨方向 1）
  frozen/<SID>.md       41 份供现有 Agent 检索的文本副本
  claims/               W3 迁移的 claims JSON
  README.md             结构与使用说明
  pending_sources.md    缺口说明
```

来源构成：

| 来源 | 数量 | 说明 |
|---|---:|---|
| W3 旧库 | 10 | 2 份会议纪要 + 8 份 Wikipedia 条目 |
| W2 产品/论文卡 | 6 | 4 份产品手册 + 2 份论文（LANMAO PSG、PLAPS） |
| W2 招聘卡 | 11 | R&D 6 + Clinics 5，补足“代表岗位” |
| 当前 CPAP/睡眠文献 | 4 | 从测试库迁入 |
| PubMed 补充 | 10 | 可穿戴验证、HSAT、睡眠中心认证、消费者睡眠技术、远程 CPAP、成本效果等 |
| **合计** | **41** | 任务书要求 40–60 |

方向覆盖：R&D 22、Clinics 19、Administration 7、Public Communication 8，均 ≥6。

## 2. 对照任务书的检查

已满足：

- 三层次：原始资料、整理卡、主题页分离；
- 每份来源有编号、标题、类型、发布者、日期、采集日期、URL/路径、方向、证据等级；
- 41 份来源、41 张卡、9 个主题页；
- 4 类以上资料：论文、百科、会议纪要、产品手册、招聘信息；
- 11 份招聘卡，覆盖 R&D 与 Clinics；
- 人工冻结闸门：新增 staging 必须填批准人才能进 frozen。

仍缺：

- **C 级来源偏多**：Wikipedia、会议纪要、企业手册、招聘摘要合计 25 份；只能当线索，不能单独支撑结论；
- **主题页仍基于旧 10 份资料**：9 页引用的主要是 S001–S010，新增的 31 份尚未系统整合；
- **缺市场/政策数据**：没有市场规模、竞争格局、医保支付、注册审批等行研核心数据；模型在回答“睡眠健康行业调研”时也明确指出了这一点；
- **claims/evidence/relations 只迁移了部分**：W3 的 claims JSON 已放入 `claims/`，但没有完整的 Evidence/Relation 账本；
- **部分元数据 unknown**：旧卡片的发布者/日期缺失，需人工补。

详见 `docs/kb-gap-report-20261202.md`。

## 3. 网页调整

- **Agent 调研设为默认模式**：不再是“五 Agent 链路”勾选框，改为 `Agent 调研 / 快速问答` 两个模式。
- **模型可选**：快速问答和 Agent 最终答案都可用下拉框选模型（默认 `qwen3.6-flash`，另有 `qwen3.7-plus`、`qwen3.8-max`、`glm-5`、`kimi-k2.5`、`deepseek-v4-pro`）。
- **批准人解释**：批准人只用于把 staging 冻进基线，不影响提问；Agent 模式填了才会冻结本轮新采来源，不填只用已有基线。
- **Agent 最终答案接模型**：采集/冻结/校验仍由五 Agent 完成，最终中文答案由模型基于证据组织；规则校验仍标注 `independent=false`。
- **主题页可浏览**：`/kb/topics` 列出 9 页，点进去渲染 Markdown；审批台新增入口。
- **结果页**显示模型名；历史点进去仍是网页结果页。

## 4. 验证

- `knowledge-agent --check`：registry 41 条，frozen=41。
- `generator-agent --check`：双源检查通过。
- `/`：41 已冻结 / 0 待审批；模型下拉与模式切换存在。
- `/kb`：200；`/kb/topics`：200；`/kb/topic/RD_sensors_and_algorithms.md`：200。
- 快速问答“睡眠健康行业调研”：模型回答 6 条 / 6 个来源，并指出缺少市场数据。
- Agent 调研“CPAP 依从性对心血管结局有什么影响”：模型回答引用 S028/S029，指出依从性与 MACCE 风险降低相关、整体 CPAP 未预防心血管事件。
- 单测：10+9+17+19+21+23 = **99 全过**。

## 5. 回滚

```bash
git revert <本轮 commit>
```

知识库迁移前的旧库备份在系统临时目录（`kb-backup-*`），不在仓库内。

## 6. 下一步

1. 补 5–8 份市场/政策来源（行业报告、医保/注册政策、企业年报）；
2. 用新来源重写 9 个主题页，把 S011–S041 整合进去；
3. 人工核验 25 份 C 级来源，能升级的升级，不能升级的标注“仅线索”；
4. 把 claims/evidence/relations 做成完整账本。