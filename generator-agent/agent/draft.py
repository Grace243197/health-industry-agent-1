# -*- coding: utf-8 -*-
"""
draft.py · 脚本模式出稿（不依赖模型）

没有 API key 时，模型模式无法写出报告。--draft 用确定性模板把
「固化基线 + 来源卡」里的原文要点组织成一份带证据索引的报告：
它只做"选取 + 排列 + 标注出处"，**不推理、不改写、不扩写**。

报告会明确写"规则模板生成，未调用模型"，避免被误认为模型结论。
"""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

from .tools import preflight

LEVEL_ORDER = {"A": 0, "B": 1, "C": 2}


def _registry_path(config) -> Path:
    return config.project_path("KB_REGISTRY", "knowledge-agent/knowledge_base/registry.jsonl")


def _load_records(config):
    path = _registry_path(config)
    if not path.is_file():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


SECTION_MARKERS = ("## 原文摘录", "## 关键观点", "## 原文（逐字保留", "## 原文(逐字保留",
                   "abstract", "summary")
SECTION_LABELS = ("background", "objective", "objectives", "methods", "method",
                  "results", "conclusions", "conclusion", "importance", "purpose",
                  "aim", "design", "setting", "participants", "interventions",
                  "measurements", "study selection", "data sources",
                  "study appraisal", "data extraction", "limitations", "findings",
                  "interpretation", "funding", "rationale", "context")
TERMINAL = re.compile(r"[.!?。！？:：;；\)]$")
NOISE_PREFIXES = ("collaborators:", "author information:", "pmid:", "doi:",
                  "conflict of interest", "funding", "copyright", "©", "keywords:")


def _clip(text: str, limit: int) -> str:
    """按词边界截断并加省略号，避免把单词/括号切成半截。"""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    window = text[:limit]
    cut = max(window.rfind(" "), window.rfind("，"), window.rfind(","),
              window.rfind("；"), window.rfind(";"))
    if cut < int(limit * 0.6):
        cut = limit
    return window[:cut].rstrip(" ，,；;") + "…"


def _normalize_url(url: str) -> str:
    value = (url or "").strip()
    if not value:
        return ""
    match = re.search(r"(?:pubmed\.ncbi\.nlm\.nih\.gov|europepmc\.org/article/MED)/(\d+)", value)
    if match:
        return "pmid:" + match.group(1)
    match = re.search(r"doi\.org/(10\.\S+)", value)
    if match:
        return "doi:" + match.group(1).lower()
    return value.rstrip("/").lower()


def _topic_terms(topic: str) -> set:
    terms = set()
    for word in re.findall(r"[A-Za-z]{3,}", topic or ""):
        terms.add(word.lower())
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", topic or ""):
        if len(run) <= 6:
            terms.add(run)
        for index in range(len(run) - 1):
            terms.add(run[index:index + 2])
    return terms


def _dedupe_records(records) -> list:
    """按 URL/PMID 合并重复登记，保留 frozen 优先、等级高、编号小的一条。"""
    order, best = [], {}
    for record in records:
        key = _normalize_url(record.get("url_or_path", "")) or (
            "id:" + str(record.get("source_id", "")))
        if key not in best:
            best[key] = record
            order.append(key)
            continue
        current = best[key]
        candidate_key = (record.get("status") != "frozen",
                         LEVEL_ORDER.get(record.get("evidence_level"), 9),
                         record.get("source_id", ""))
        current_key = (current.get("status") != "frozen",
                       LEVEL_ORDER.get(current.get("evidence_level"), 9),
                       current.get("source_id", ""))
        if candidate_key < current_key:
            best[key] = record
    return [best[key] for key in order]


def _relevant(items, topic: str) -> list:
    """按主题词过滤跑题来源；无法判断相关性时宁可不删。"""
    terms = _topic_terms(topic)
    if not terms or not items:
        return items
    scored = []
    for item in items:
        blob = item.get("haystack") or (
            item.get("title", "") + " " + item.get("snippet", "")).lower()
        scored.append((item, len({term for term in terms if term in blob})))
    if max(score for _, score in scored) < 2:
        return items
    kept = [item for item, score in scored if score >= 2]
    return kept or items


def _score_sentence(raw: str, cleaned: str) -> tuple:
    """结果/结论句优先；方法句降权；带数字与统计量的句子加分。"""
    lowered = raw.strip().lower()
    score = 0
    if re.match(r"^(results?|conclusions?|findings|interpretation)\b", lowered):
        score += 5
    if re.match(r"^(methods?|study selection|data sources|design|setting|"
                r"participants|interventions)\b", lowered):
        score -= 4
    if re.search(r"\d", cleaned):
        score += 2
    if re.search(r"\b(ci|hr|or|rr|p\s*[<=])\b", lowered):
        score += 1
    hits = sum(1 for word in ("adherence", "cardiovascular", "hazard", "risk",
                              "outcome", "events", "associated", "reduction")
               if word in lowered)
    score += min(hits, 3)
    if re.search(r"hazard ratio|reduced risk|associated with|did not prevent|"
                 r"no differences", lowered):
        score += 4
    if "mean [sd]" in lowered or "body mass index" in lowered:
        score -= 4
    return score, len(cleaned)


def _snippet(text: str, limit: int = 220) -> str:
    """从来源卡/入库文件里取一段可引用的正文。

    入库文件的结构是：元数据头 + "## 原文（逐字保留）" + 原始来源卡。
    原始来源卡自己又有 "## 原文摘录" 或 "## 关键观点"。所以：
      1) 找到最内层的内容小节；
      2) 取小节里的正文行（丢掉标题、表格、元数据），拼回被硬换行打散的段落；
      3) 按句切分，挑一句最有实质内容、且不含 doi 的。
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""

    hits = [index for index, line in enumerate(lines)
            if any(line.lower().startswith(marker.lower()) for marker in SECTION_MARKERS)]
    start = hits[-1] + 1 if hits else 0

    # PubMed 的 efetch 文本里，标题与作者单位排在 "Abstract" 之前；
    # 若小节内出现 Abstract 标记，就从它之后开始取，避免摘到作者名单。
    for index in range(len(lines) - 1, start - 1, -1):
        if lines[index].lower().startswith("abstract"):
            start = index + 1
            break
    else:
        # 有些记录没有 Abstract 标题，直接在作者信息后接 BACKGROUND/METHODS
        structured = re.compile(
            r"^(background|objective|objectives|methods?|results?|conclusions?|"
            r"importance|purpose|aim|design|setting|participants|interventions)\b",
            re.IGNORECASE)
        for index in range(start, len(lines)):
            if structured.match(lines[index]):
                start = index
                break

    prose = []
    for line in lines[start:]:
        if line.startswith(("#", "|", ">")):
            continue
        cleaned = re.sub(r"^[-*]\s+", "", line)
        cleaned = re.sub(r"\*\*|__|`", "", cleaned)
        if cleaned.lower().startswith(NOISE_PREFIXES):
            continue
        # 硬换行后的短行（如 "outcomes."）是上一句的续行，不能当噪声丢掉
        if len(cleaned) >= 20 or (prose and not TERMINAL.search(prose[-1])):
            prose.append(cleaned)
        if sum(len(item) for item in prose) > 4000:
            break
    if not prose:
        return ""

    body = re.sub(r"\s+", " ", " ".join(prose)).strip()
    sentences = re.split(r"(?<=[。！？])|(?<=[.!?])\s+(?=[A-Z0-9(\[])", body)
    usable = []
    for sentence in sentences:
        raw_sentence = sentence.strip()
        cleaned = re.sub(r"^(?:{0})\s*[:：]\s*".format("|".join(SECTION_LABELS)),
                         "", raw_sentence, flags=re.IGNORECASE)
        if (len(cleaned) >= 40 and "doi:" not in cleaned.lower()
                and "copyright" not in cleaned.lower()):
            usable.append((raw_sentence, cleaned))
    if usable:
        best = max(usable, key=lambda pair: _score_sentence(*pair))
        return _clip(best[1], limit)
    return _clip(body, limit)


def draft_report(config, topic: str = "", limit: int = 8, exclude=None) -> dict:
    """exclude：要排除的 source_id 集合。校验驳回后重写时用它剔除问题来源。"""
    exclude = set(exclude or [])
    ok, message = preflight(config)
    if not ok:
        return {"ok": False, "message": message}

    kb_root = _registry_path(config).parent
    records = [r for r in _load_records(config)
               if r.get("status") in ("frozen", "staging")]
    if not records:
        return {"ok": False, "message": "registry 里没有 frozen / staging 条目，先跑知识库入库"}
    raw_count = len(records)
    records = _dedupe_records(records)
    duplicates_removed = raw_count - len(records)

    items = []
    for record in records:
        if record.get("source_id") in exclude:
            continue                      # 被校验驳回的来源，不再引用
        path = kb_root / record.get("path", "")
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        items.append({
            "source_id": record.get("source_id"),
            "title": record.get("title", ""),
            "level": record.get("evidence_level", "C"),
            "status": record.get("status"),
            "snippet": _snippet(text),
            "haystack": (record.get("title", "") + " " + text).lower(),
        })
    # 可信的排前面：frozen 优先，其次 A→C
    items.sort(key=lambda i: (i["status"] != "frozen", LEVEL_ORDER.get(i["level"], 9)))
    items = [i for i in items if i["snippet"]]
    items = _relevant(items, topic)
    items = items[:limit]
    if not items:
        return {"ok": False, "message": "所有条目都没抽出可引用片段"}

    frozen = sum(1 for i in items if i["status"] == "frozen")
    staging = len(items) - frozen
    stamp = datetime.datetime.now()
    title = topic.strip() or "成人睡眠监测调研报告"

    lines = [
        "# {0}".format(title),
        "",
        "> 生成时间：{0} ｜ 引用条目：{1}（frozen {2} / staging {3}）".format(
            stamp.strftime("%Y-%m-%d %H:%M"), len(items), frozen, staging),
        "> 生成方式：**规则模板（未调用模型）**，只做原文要点选取与出处标注，不做推理。",
        "> 证据要点保留原文语言（多为英文），未做机器翻译；中文仅用于标题与结构。",
    ]
    if duplicates_removed:
        lines.append("> 去重：按 URL/PMID 合并 {0} 条重复登记（去重前 {1} 条）。".format(
            duplicates_removed, raw_count))
    lines.extend([
        "",
        "## 一、结论要点",
        "",
    ])
    for item in items[:6]:
        lines.append("- {0} [{1} | {2}]".format(item["snippet"], item["source_id"], item["level"]))

    lines.extend([
        "",
        "## 二、证据清单",
        "",
        "| # | source_id | 等级 | 状态 | 来源标题 | 原文要点 |",
        "| --- | --- | --- | --- | --- | --- |",
    ])
    for index, item in enumerate(items, 1):
        lines.append("| {0} | {1} | {2} | {3} | {4} | {5} |".format(
            index, item["source_id"], item["level"], item["status"],
            item["title"][:30].replace("|", "／"), item["snippet"].replace("|", "／")))

    lines.extend([
        "",
        "## 三、局限",
        "",
        "- 规则模板不做推理，只罗列原文要点；结论性判断需要模型或人工完成。",
        "- staging 条目尚未经人工批准，不能当固化基线引用。",
        "- C 级来源（企业宣传等）不能单独支撑最终结论。",
        "",
        "## 证据索引",
        "",
        "| # | 结论（claim） | source_id | 等级 | 原文位置 |",
        "| --- | --- | --- | --- | --- |",
    ])
    for index, item in enumerate(items, 1):
        lines.append("| {0} | {1} | {2} | {3} | {4} |".format(
            index, item["snippet"][:60].replace("|", "／"), item["source_id"],
            item["level"], "knowledge_base/" + ("frozen" if item["status"] == "frozen" else "staging")))

    markdown = "\n".join(lines) + "\n"
    reports = Path(config.workspace)
    reports.mkdir(parents=True, exist_ok=True)
    path = reports / "report_{0}.md".format(stamp.strftime("%Y%m%d-%H%M%S"))
    path.write_text(markdown, encoding="utf-8")

    return {"ok": True, "path": str(path), "markdown": markdown,
            "items": len(items), "frozen": frozen, "staging": staging,
            "duplicates_removed": duplicates_removed}