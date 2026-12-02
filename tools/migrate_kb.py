# -*- coding: utf-8 -*-
"""
migrate_kb.py · 把历史知识库迁进行研调研知识库，并补齐到 40 份来源

来源：
  - W3 代码包里的 knowledge_base（10 份原始资料 + 10 张卡 + 9 个主题页）
  - W2 的 source_cards（8 份产品/论文卡 + 11 份招聘卡；跳过与 W3 重复的 2 份会议纪要）
  - 当前 knowledge-agent 里的 4 份 CPAP/睡眠文献
  - PubMed 补 9 份摘要（覆盖 R&D/Clinics/Administration/Public Communication）

结构（按 W3 README 与老师任务书）：
  knowledge-agent/knowledge_base/
    registry.jsonl
    sources/<SID>/raw.md|raw.pdf + extracted.md
    cards/<SID>.md
    topics/*.md（9 页）
    frozen/<SID>.md（供现有 Agent 检索）
    claims/*.json
    README.md
    pending_sources.md

用法：
  python tools/migrate_kb.py
  python tools/migrate_kb.py --no-pubmed
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import shutil
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent           # temp-repo-1
WORKSPACE = ROOT.parent                                # 行业实践项目
W3_ZIP = WORKSPACE / "W3-代码化多Agent工具（10-21~10-27）" / \
    "general-domain-research-multi-agent-tool-1027.zip"
W2_DIR = WORKSPACE / "W2-轻量工作流v1（10-09~10-16）" / "knowledge"
TARGET = ROOT / "knowledge-agent" / "knowledge_base"
TMP_TARGET = ROOT / "knowledge-agent" / "_kb_new"
NOW = datetime.datetime.now().isoformat(timespec="seconds")
TODAY = datetime.date.today().isoformat()
DOMAIN = "成人睡眠健康"

PUBMED_PICKS = [
    ("36016077", ["RD"], "睡眠监测"),
    ("28162150", ["CL"], "睡眠诊疗"),
    ("38531656", ["AD"], "服务运营"),
    ("37917155", ["PC", "RD"], "公众传播"),
    ("37323036", ["CL", "AD"], "睡眠治疗"),
    ("31957641", ["AD"], "服务运营"),
    ("30789439", ["RD", "PC"], "睡眠监测"),
    ("37573859", ["AD", "CL"], "服务运营"),
    ("29734997", ["AD", "PC"], "公众传播"),
    ("36217083", ["CL"], "睡眠诊疗"),
]


def _clean(text: str) -> str:
    return re.sub(r"[ \t]+", " ", (text or "")).strip()


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _parse_card_fields(text: str) -> dict:
    fields = {}
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip().strip("*`") for c in line.strip("|").split("|")]
        if len(cells) < 2:
            continue
        key, value = cells[0].strip("* "), cells[1]
        if key and value and key not in ("字段", "---"):
            fields[key] = value
    return fields


def _card(sid: str, title: str, meta: dict, summary: str, points: list[str],
          snippet: str, limits: str) -> str:
    lines = [
        "# {0}".format(title),
        "",
        "- **source_id**: {0}".format(sid),
        "- **type**: {0}".format(meta.get("type", "other")),
        "- **publisher**: {0}".format(meta.get("publisher", "unknown")),
        "- **publish_date**: {0}".format(meta.get("publish_date", "unknown")),
        "- **ingest_date**: {0}".format(meta.get("ingest_date", TODAY)),
        "- **url_or_path**: {0}".format(meta.get("url_or_path", "")),
        "- **access**: {0}".format(meta.get("access", "public")),
        "- **evidence_level**: {0}".format(meta.get("evidence_level", "C")),
        "- **topics**: {0}".format(json.dumps(meta.get("topics", []), ensure_ascii=False)),
        "- **notes**: {0}".format(meta.get("notes", "")),
        "",
        "## 摘要",
        "",
        summary or "（摘要待补充）",
        "",
        "## 关键观点",
        "",
    ]
    lines.extend("- {0}".format(point) for point in points if point)
    lines.extend([
        "",
        "## 支持片段（带原文位置）",
        "",
        snippet or "（待补原文位置）",
        "",
        "## 适用范围 / 限制",
        "",
        limits or "（待补充）",
        "",
    ])
    return "\n".join(lines)


def _record(sid: str, card_meta: dict, raw_rel: str, extracted_rel: str,
            card_rel: str) -> dict:
    return {
        "source_id": sid,
        "title": card_meta.get("title", ""),
        "type": card_meta.get("type", "other"),
        "publisher": card_meta.get("publisher", "unknown"),
        "publish_date": card_meta.get("publish_date", "unknown"),
        "ingest_date": card_meta.get("ingest_date", TODAY),
        "url_or_path": card_meta.get("url_or_path", ""),
        "domain": DOMAIN,
        "theme": card_meta.get("theme", "睡眠健康"),
        "topics": card_meta.get("topics", []),
        "access": card_meta.get("access", "public"),
        "evidence_level": card_meta.get("evidence_level", "C"),
        "notes": card_meta.get("notes", ""),
        "raw_path": raw_rel,
        "extracted_path": extracted_rel,
        "card_path": card_rel,
        "path": "frozen/{0}.md".format(sid),
        "status": "frozen",
        "approved_by": "课程数据迁移",
        "approved_at": NOW,
        "frozen_at": NOW,
        "version": 1,
        "updated_at": NOW,
    }


def _add_source(sid, title, meta, extracted, summary, points, snippet, limits,
                raw_bytes=None, raw_suffix=".md"):
    source_dir = TMP_TARGET / "sources" / sid
    source_dir.mkdir(parents=True, exist_ok=True)
    if raw_bytes is not None:
        (source_dir / ("raw" + raw_suffix)).write_bytes(raw_bytes)
    else:
        _write(source_dir / "raw.md", extracted)
    _write(source_dir / "extracted.md", extracted)
    _write(TMP_TARGET / "frozen" / (sid + ".md"), extracted)
    meta = dict(meta)
    meta["title"] = title
    card_text = _card(sid, title, meta, summary, points, snippet, limits)
    card_path = TMP_TARGET / "cards" / (sid + ".md")
    _write(card_path, card_text)
    raw_rel = "knowledge-agent/knowledge_base/sources/{0}/raw{1}".format(sid, raw_suffix)
    extracted_rel = "knowledge-agent/knowledge_base/sources/{0}/extracted.md".format(sid)
    card_rel = "knowledge-agent/knowledge_base/cards/{0}.md".format(sid)
    return _record(sid, meta, raw_rel, extracted_rel, card_rel)


def migrate_w3(records: list) -> None:
    if not W3_ZIP.is_file():
        raise FileNotFoundError("找不到 W3 压缩包：{0}".format(W3_ZIP))
    with zipfile.ZipFile(W3_ZIP) as zf:
        prefix = "general-domain-research-multi-agent-tool/knowledge_base/"
        old_registry = {}
        for line in zf.read(prefix + "registry.jsonl").decode("utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            item = json.loads(line)
            if item.get("source_id", "").startswith("S"):
                old_registry[item["source_id"]] = item

        for sid in sorted(old_registry):
            old = old_registry[sid]
            raw_name = "sources/{0}/raw.md".format(sid)
            ext_name = "sources/{0}/extracted.md".format(sid)
            card_name = "cards/{0}.md".format(sid)
            raw = zf.read(prefix + raw_name).decode("utf-8", errors="replace")
            ext = zf.read(prefix + ext_name).decode("utf-8", errors="replace")
            card_text = zf.read(prefix + card_name).decode("utf-8", errors="replace")
            meta = {
                "title": old.get("title", sid),
                "type": old.get("type", "other"),
                "publisher": old.get("publisher", "unknown"),
                "publish_date": old.get("publish_date", "unknown"),
                "ingest_date": old.get("ingest_date", TODAY),
                "url_or_path": old.get("url_or_path", ""),
                "theme": old.get("theme", "睡眠健康"),
                "topics": old.get("topics", []),
                "access": old.get("access", "public"),
                "evidence_level": old.get("evidence_level", "C"),
                "notes": old.get("notes", "W3 知识库迁移"),
            }
            if not meta["topics"]:
                if "华为" in meta["title"]:
                    meta["topics"] = ["RD"]
                    meta["publisher"] = "华为技术有限公司"
                elif "脑机" in meta["title"]:
                    meta["topics"] = ["RD", "CL"]
                    meta["publisher"] = "某脑机接口企业"
                else:
                    meta["topics"] = ["RD"]
            source_dir = TMP_TARGET / "sources" / sid
            _write(source_dir / "raw.md", raw)
            _write(source_dir / "extracted.md", ext)
            _write(TMP_TARGET / "frozen" / (sid + ".md"), ext)
            _write(TMP_TARGET / "cards" / (sid + ".md"), card_text)
            records.append(_record(sid, meta,
                                   "knowledge-agent/knowledge_base/sources/{0}/raw.md".format(sid),
                                   "knowledge-agent/knowledge_base/sources/{0}/extracted.md".format(sid),
                                   "knowledge-agent/knowledge_base/cards/{0}.md".format(sid)))

        for name in zf.namelist():
            if not name.startswith(prefix + "topics/") or name.endswith("/"):
                continue
            rel = name[len(prefix + "topics/"):]
            if not rel.endswith(".md"):
                continue
            _write(TMP_TARGET / "topics" / rel,
                   zf.read(name).decode("utf-8", errors="replace"))

        for label in ("R&D/claims_rd.json", "Clinics/claims_clinics.json"):
            name = prefix + "topics/" + label
            if name in zf.namelist():
                _write(TMP_TARGET / "claims" / Path(label).name,
                       zf.read(name).decode("utf-8", errors="replace"))


def migrate_w2(records: list, start_id: int) -> int:
    card_dir = W2_DIR / "source_cards"
    extracted_dir = W2_DIR / "extracted"
    raw_dir = W2_DIR / "raw"
    if not card_dir.is_dir():
        return start_id

    next_id = start_id
    for card in sorted(card_dir.glob("*.md")):
        if card.name.startswith("JOB-"):
            continue
        fields = _parse_card_fields(card.read_text(encoding="utf-8", errors="replace"))
        old_id = fields.get("来源编号", "")
        if old_id in ("SRC005", "SRC006"):
            continue  # 与 W3 S001/S002 会议纪要重复
        extracted_path = extracted_dir / (old_id + "_extracted.txt")
        if extracted_path.is_file():
            extracted = extracted_path.read_text(encoding="utf-8", errors="replace")
        else:
            extracted = card.read_text(encoding="utf-8", errors="replace")
        title = fields.get("标题") or card.stem
        is_paper = old_id in ("SRC007", "SRC008")
        meta = {
            "type": "paper" if is_paper else "product_manual",
            "publisher": fields.get("发布者") or fields.get("机构归属") or "unknown",
            "publish_date": fields.get("发布日期", "unknown"),
            "ingest_date": fields.get("采集日期", TODAY),
            "url_or_path": fields.get("URL/DOI") or fields.get("文件路径", ""),
            "theme": "睡眠监测" if not is_paper else "睡眠监测证据",
            "topics": ["RD"] if old_id != "SRC008" else ["RD", "CL"],
            "access": "internal",
            "evidence_level": "B" if is_paper else "C",
            "notes": "论文预印本/全文" if is_paper else "企业产品手册，企业自述",
        }
        raw_bytes, raw_suffix = None, ".md"
        raw_pdf = raw_dir / (title + ".pdf")
        if raw_pdf.is_file():
            raw_bytes = raw_pdf.read_bytes()
            raw_suffix = ".pdf"
        sid = "S{0:03d}".format(next_id)
        summary = extracted[:600].replace("\n", " ").strip()
        points = [line.strip("- ").strip() for line in extracted.splitlines()
                  if line.strip().startswith("- ")][:5]
        records.append(_add_source(
            sid, title, meta, extracted, summary, points,
            extracted[:500].replace("\n", " "), meta["notes"],
            raw_bytes=raw_bytes, raw_suffix=raw_suffix))
        next_id += 1

    for card in sorted(card_dir.glob("JOB-*.md")):
        fields = _parse_card_fields(card.read_text(encoding="utf-8", errors="replace"))
        role = fields.get("岗位名称", card.stem)
        company = fields.get("公司/机构名", "unknown")
        title = "{0} · {1}".format(role, company)
        direction = "RD" if "JOB-RD" in card.stem else "CL"
        extracted = card.read_text(encoding="utf-8", errors="replace")
        meta = {
            "type": "job_post",
            "publisher": company,
            "publish_date": fields.get("检索日期", "unknown"),
            "ingest_date": fields.get("检索日期", TODAY),
            "url_or_path": fields.get("URL", ""),
            "theme": "代表岗位",
            "topics": [direction],
            "access": "public",
            "evidence_level": "C",
            "notes": "招聘检索摘要，非逐字原文",
        }
        sid = "S{0:03d}".format(next_id)
        records.append(_add_source(
            sid, title, meta, extracted, extracted[:400].replace("\n", " "),
            [role + " @ " + company, fields.get("地区", ""), fields.get("薪资", "")],
            fields.get("URL", ""), meta["notes"]))
        next_id += 1
    return next_id


def migrate_current(records: list, start_id: int) -> int:
    registry = TARGET / "registry.jsonl"
    if not registry.is_file():
        return start_id
    next_id = start_id
    for line in registry.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        old = json.loads(line)
        if old.get("status") not in ("frozen", "staging"):
            continue
        path = TARGET / old.get("path", "")
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        sid = "S{0:03d}".format(next_id)
        title = old.get("title", sid)
        lowered = title.lower()
        if any(key in lowered for key in ("nutrition interactions", "immune-related disease")):
            continue  # 旧测试库里与睡眠行业无关的两篇
        topic = "CL" if "CPAP" in title or "Cardiovascular" in title else "RD"
        meta = {
            "type": "paper",
            "publisher": "PubMed",
            "publish_date": "unknown",
            "ingest_date": TODAY,
            "url_or_path": old.get("url_or_path", ""),
            "theme": "睡眠治疗",
            "topics": [topic] if "CPAP" in title else [topic, "PC"],
            "access": "public",
            "evidence_level": old.get("evidence_level", "A"),
            "notes": "从当前测试库迁移；PubMed 摘要/原文片段",
        }
        records.append(_add_source(
            sid, title, meta, text, text[:500].replace("\n", " "),
            [s.strip() for s in re.split(r"(?<=[.!?])\s+", text)[:3]],
            text[:500].replace("\n", " "), meta["notes"]))
        next_id += 1
    return next_id


def _pubmed_get(url: str, timeout: int = 30) -> str:
    request = urllib.request.Request(url, headers={
        "User-Agent": "sleep-research-agent/3.0 (+student project)"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def _abstract_body(text: str) -> str:
    match = re.search(r"(?im)^\s*(BACKGROUND|OBJECTIVE|OBJECTIVES|IMPORTANCE|"
                      r"INTRODUCTION|PURPOSE|AIM|CONTEXT)\s*:", text)
    return text[match.start():].strip() if match else text.strip()


def migrate_pubmed(records: list, start_id: int) -> int:
    next_id = start_id
    for pmid, topics, theme in PUBMED_PICKS:
        try:
            summary = json.loads(_pubmed_get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
                "?db=pubmed&retmode=json&id=" + pmid))
            item = (summary.get("result") or {}).get(pmid) or {}
            title = _clean(item.get("title") or "")
            if not title:
                continue
            journal = _clean(item.get("fulljournalname") or "PubMed")
            date = _clean(item.get("pubdate") or "unknown")
            raw = _pubmed_get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
                "?db=pubmed&rettype=abstract&retmode=text&id=" + pmid)
            abstract = _abstract_body(raw)
            if len(abstract) < 200:
                continue
            sid = "S{0:03d}".format(next_id)
            meta = {
                "type": "paper",
                "publisher": journal,
                "publish_date": date,
                "ingest_date": TODAY,
                "url_or_path": "https://pubmed.ncbi.nlm.nih.gov/{0}/".format(pmid),
                "theme": theme,
                "topics": topics,
                "access": "public",
                "evidence_level": "A",
                "notes": "PubMed 摘要，未读全文；补充来源",
            }
            records.append(_add_source(
                sid, title, meta, abstract, abstract[:600].replace("\n", " "),
                [s.strip() for s in re.split(r"(?<=[.!?])\s+", abstract)[:3]],
                abstract[:500].replace("\n", " "),
                "PubMed 摘要，未读全文；数字与结论需回原文核对。"))
            next_id += 1
        except Exception:                                    # noqa: BLE001
            continue
    return next_id


def main() -> int:
    parser = argparse.ArgumentParser(description="迁移并重建行研知识库")
    parser.add_argument("--no-pubmed", action="store_true")
    args = parser.parse_args()

    if TMP_TARGET.exists():
        shutil.rmtree(TMP_TARGET)
    TMP_TARGET.mkdir(parents=True)
    (TMP_TARGET / "topics").mkdir()
    (TMP_TARGET / "claims").mkdir()

    records = []
    migrate_w3(records)
    next_id = migrate_w2(records, 11)
    next_id = migrate_current(records, next_id)
    if not args.no_pubmed:
        next_id = migrate_pubmed(records, next_id)

    # 主题页/claims 已由 W3 复制；补一个索引
    topic_files = sorted((TMP_TARGET / "topics").glob("*.md"))
    _write(TMP_TARGET / "README.md", "\n".join([
        "# 成人睡眠健康行业调研知识库",
        "",
        "- 来源：{0} 份（registry.jsonl）".format(len(records)),
        "- 整理卡：{0} 张（cards/）".format(len(list((TMP_TARGET / 'cards').glob('*.md')))),
        "- 主题页：{0} 页（topics/）".format(len(topic_files)),
        "- 招聘卡：{0} 份".format(sum(1 for r in records if r['type'] == 'job_post')),
        "",
        "## 结构",
        "",
        "```text",
        "sources/<SID>/raw.* + extracted.md   原始资料与提取文本",
        "cards/<SID>.md                        每份来源一张整理卡",
        "topics/*.md                           9 个方向主题页 + 跨方向综合",
        "frozen/<SID>.md                       供现有 Agent 检索的文本副本",
        "registry.jsonl                        来源登记表",
        "claims/                               从 W3 迁移的 claims JSON",
        "```",
        "",
        "## 方向覆盖",
        "",
        "- R&D：传感器、算法、可穿戴、产品手册、研发岗位",
        "- Clinics：PSG、OSA、CPAP、临床服务、临床岗位",
        "- Administration：服务条件、人员、流程、成本",
        "- Public Communication：科普、宣传、消费者设备",
        "",
        "> 迁移自 W3/W2 的旧知识库；Wikipedia 与会议纪要仍为 C 级，"
        "需要人工核验或补充 A/B 级来源后才能单独支撑结论。",
        "",
    ]))

    pending = ["# 待补充来源", ""]
    if len(records) < 40:
        pending.append("当前 {0} 份，距任务书 40 份还差 {1} 份。".format(
            len(records), 40 - len(records)))
        pending.append("")
        pending.append("优先补充：每个方向不足 6 份的来源；A/B 级指南、行业报告、真实招聘。")
    else:
        pending.append("当前已达到 40 份；下一步是把新来源整合进 9 个主题页并人工核验 C 级来源。")
    _write(TMP_TARGET / "pending_sources.md", "\n".join(pending) + "\n")

    registry_path = TMP_TARGET / "registry.jsonl"
    registry_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
        encoding="utf-8")

    # 备份旧库到系统临时目录，再替换
    backup = Path(tempfile.gettempdir()) / "kb-backup-{0}".format(
        datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    if TARGET.exists():
        shutil.copytree(TARGET, backup)
        shutil.rmtree(TARGET)
    TMP_TARGET.rename(TARGET)

    counts = {}
    for record in records:
        for topic in record.get("topics", []):
            counts[topic] = counts.get(topic, 0) + 1
    print("知识库已重建：{0} 份来源，{1} 张卡，{2} 个主题页".format(
        len(records), len(list((TARGET / 'cards').glob('*.md'))),
        len(list((TARGET / 'topics').glob('*.md')))))
    print("方向计数：{0}".format(counts))
    print("旧库备份：{0}".format(backup))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())