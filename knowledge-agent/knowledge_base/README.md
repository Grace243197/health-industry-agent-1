# 知识库 README

> 本目录为 health-industry-agent-1 项目的本地知识库。
> 结构遵循 Evidence-centric Hybrid Knowledge Base 架构。

## 目录结构

```
knowledge_base/
├── registry.jsonl         来源登记表（JSONL，一行一条）
├── sources/<SID>/         原始资料（extracted.md 为提取文本）
├── cards/<SID>.md          整理卡（每份来源的摘要与关键观点）
├── frozen/<SID>.md        冻结副本（供 Agent 检索，只读）
├── topics/                 主题页（综合多来源形成的知识页面）
├── claims/                 研究结论与证据关系（JSON）
└── README.md               本文件
```

## 当前内容

### 域一：成人睡眠健康（睡眠监测）

来源 SRC001-SRC041（41 份），涵盖 R&D/Clinics/Administration/Public Communication 四方向。

### 域二：健康行业实践·企业调研（TimePie 时光派）

来源 SRC042-SRC051（10 份），2026-12-02 入库。

| 主题页 | 文件 |
|---|---|
| 公司概况与工商信息 | `topics/TimePie-公司概况与工商信息.md` |
| 创始人团队与高管 | `topics/TimePie-创始人团队与高管.md` |
| 产品与服务体系 | `topics/TimePie-产品与服务体系.md` |
| 融资与商业模式 | `topics/TimePie-融资与商业模式.md` |
| 争议与监管风险 | `topics/TimePie-争议与监管风险.md` |
| 交叉综合分析 | `topics/TimePie-交叉综合分析.md` |

## 证据等级说明

| 等级 | 含义 | 示例 |
|---|---|---|
| A | 政府/标准/同行评审，或多源交叉验证 | 工商登记、国标、PubMed论文 |
| B | 单一权威来源 | WHO、行业白皮书、独立媒体报道 |
| C | 企业宣传或未交叉验证 | 官网、企业新闻稿、百科词条 |

## 使用方式

1. **人工查阅**：直接打开 `topics/` 下的 Markdown 文件
2. **Agent 检索**：`knowledge-agent/run_cli.py search "<查询>"`
3. **新增来源**：放入 `sources/<SID>/extracted.md`，创建 `cards/<SID>.md`，更新 `registry.jsonl`

## 更新日期

- TimePie 域：2026-12-02（qwen-mao 调研入库）
- 睡眠健康域：2026-12-02（V13 迁移）