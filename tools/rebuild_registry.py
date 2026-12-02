# -*- coding: utf-8 -*-
"""从 frozen/*.md 重建 registry.jsonl —— 不丢已有记录，只补回丢失的。"""
import json, re, os
from pathlib import Path

KB = Path(__file__).resolve().parent.parent / "knowledge-agent" / "knowledge_base"
REG = KB / "registry.jsonl"
FROZEN = KB / "frozen"

def parse_frozen(text: str, filename: str) -> dict:
    """从 frozen md 提取元信息。"""
    record = {"source_id": Path(filename).stem, "path": "frozen/" + filename}

    # 标题：第一个 # 行
    title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    if title_match:
        record["title"] = title_match.group(1).strip()
    else:
        record["title"] = record["source_id"]

    # yaml-like 字段
    for key in ("source_id", "source_type", "evidence_level", "url_or_path",
                 "publisher", "publish_date", "ingest_date", "domain", "notes",
                 "approved_by", "approved_at", "frozen_at", "origin_file"):
        m = re.search(rf"^-\s+{key}:\s*(.+)$", text, re.MULTILINE)
        if m:
            val = m.group(1).strip()
            # 清理 evidence_level 里的注释
            if key == "evidence_level":
                val = re.sub(r"[（(].*$", "", val).strip()
            if key == "source_type" and not record.get("type"):
                record["type"] = val
            record[key] = val

    record.setdefault("type", record.get("source_type", "unknown"))
    record.setdefault("evidence_level", "C")
    record.setdefault("status", "frozen")
    record.setdefault("version", 1)
    return record

def main():
    # 读现有 registry
    existing = {}
    if REG.is_file():
        for line in REG.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
                existing[r["source_id"]] = r
            except json.JSONDecodeError:
                continue
    print("现有 registry: {0} 条".format(len(existing)))

    # 扫描 frozen/ 目录
    recovered = 0
    for md_path in sorted(FROZEN.glob("*.md")):
        sid = md_path.stem
        if sid in existing:
            continue
        text = md_path.read_text(encoding="utf-8", errors="replace")
        record = parse_frozen(text, md_path.name)
        existing[sid] = record
        recovered += 1
        print("  恢复: {0} - {1} [{2}]".format(sid, record.get("title", "")[:60], record["evidence_level"]))

    # 补充 type 字段（兼容 source_type）
    for r in existing.values():
        if not r.get("type") or r["type"] == "unknown":
            r["type"] = r.get("source_type", "unknown")

    # 写回
    lines = [json.dumps(r, ensure_ascii=False) for r in existing.values()]
    REG.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n重建完成：共 {0} 条（保留 {1} + 恢复 {2}）".format(
        len(existing), len(existing) - recovered, recovered))

if __name__ == "__main__":
    main()