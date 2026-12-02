# -*- coding: utf-8 -*-
"""
industry_report.py · 四方向行业调研报告

按任务书要求，一次生成覆盖 R&D / Clinics / Administration / Public Communication
四个方向 + 代表岗位 + 跨方向综合的中文报告。

证据优先级：
  1. 本地知识库 9 个主题页与来源卡；
  2. 知识库里的招聘卡（R&D/Clinics）；
  3. 公开机构页面（NHS / WHO / NICE / AASM），首次使用时抓取并写入 staging。

无模型时退化为“主题页 + 岗位卡”的规则汇总，并明确标注未调用模型。
"""

from __future__ import annotations

import datetime
import html
import json
import re
import urllib.request
from pathlib import Path

import ask_report
from web_search import search_web, fetch_page

ROOT = ask_report.ROOT
KB = ROOT / "knowledge-agent" / "knowledge_base"
TOPICS = KB / "topics"
REGISTRY = KB / "registry.jsonl"
OUTPUT = ask_report.OUTPUT

WEB_SEEDS = [
    ("https://www.nhs.uk/conditions/sleep-apnoea/", "NHS: Sleep apnoea", ["CL", "AD"], "B"),
    ("https://www.who.int/news-room/fact-sheets/detail/insomnia",
     "WHO: Insomnia", ["PC", "CL"], "B"),
    ("https://www.nice.org.uk/guidance/ng202", "NICE NG202: Obstructive sleep apnoea", ["AD", "CL"], "B"),
    ("https://aasm.org/consumer-sleep-technology/",
     "AASM: Consumer sleep technology", ["PC", "AD"], "B"),
]

DIRECTIONS = [
    ("RD", "R&D：研究与开发", "睡眠监测设备、可穿戴技术、数据分析或数字化干预产品"),
    ("CL", "Clinics：临床诊疗与服务", "睡眠门诊的评估、检查、干预、随访及专业协作"),
    ("AD", "Administration：管理与运营", "人员、设备、流程、资源和质量管理"),
    ("PC", "Public Communication：公共传播与健康沟通", "睡眠科普、患者教育、机构与产品的信息传播"),
]


def _load_registry() -> list:
    if not REGISTRY.is_file():
        return []
    records = []
    for line in REGISTRY.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def _save_registry(records: list) -> None:
    REGISTRY.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
                        encoding="utf-8")


def _next_id(records: list) -> str:
    max_n = 0
    for record in records:
        match = re.match(r"S(\d+)", record.get("source_id", ""))
        if match:
            max_n = max(max_n, int(match.group(1)))
    return "S{0:03d}".format(max_n + 1)


def _fetch(url: str, timeout: int = 15) -> tuple[str, str]:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read().decode("utf-8", errors="replace")
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(re.sub(r"\s+", " ", text)).strip()
    return raw, text


def _add_web_sources(records: list) -> list:
    """抓取公开机构页面并写入 staging；失败就跳过，不影响报告。"""
    added = []
    known = {record.get("url_or_path", "") for record in records}
    for url, title, topics, level in WEB_SEEDS:
        if url in known:
            continue
        try:
            raw, text = _fetch(url)
        except Exception:                                   # noqa: BLE001
            continue
        if len(text) < 400:
            continue
        sid = _next_id(records)
        source_dir = KB / "sources" / sid
        source_dir.mkdir(parents=True, exist_ok=True)
        (source_dir / "raw.html").write_text(raw, encoding="utf-8")
        (source_dir / "extracted.md").write_text(text, encoding="utf-8")
        card = "\n".join([
            "# {0}".format(title),
            "",
            "- **source_id**: {0}".format(sid),
            "- **type**: web",
            "- **publisher**: {0}".format(url.split("/")[2]),
            "- **publish_date**: unknown",
            "- **ingest_date**: {0}".format(datetime.date.today().isoformat()),
            "- **url_or_path**: {0}".format(url),
            "- **evidence_level**: {0}".format(level),
            "- **topics**: {0}".format(json.dumps(topics, ensure_ascii=False)),
            "- **notes**: 公开机构页面，自动抓取，待人工核验",
            "",
            "## 摘要",
            "",
            text[:800],
            "",
            "## 原文摘录",
            "",
            text[:3000],
            "",
        ])
        (KB / "cards" / (sid + ".md")).write_text(card, encoding="utf-8")
        (KB / "staging" / (sid + ".md")).write_text(text, encoding="utf-8")
        record = {
            "source_id": sid,
            "title": title,
            "type": "web",
            "publisher": url.split("/")[2],
            "publish_date": "unknown",
            "ingest_date": datetime.date.today().isoformat(),
            "url_or_path": url,
            "domain": "成人睡眠健康",
            "theme": "行业机构资料",
            "topics": topics,
            "access": "public",
            "evidence_level": level,
            "notes": "公开机构页面，自动抓取，待人工核验",
            "raw_path": "knowledge-agent/knowledge_base/sources/{0}/raw.html".format(sid),
            "extracted_path": "knowledge-agent/knowledge_base/sources/{0}/extracted.md".format(sid),
            "card_path": "knowledge-agent/knowledge_base/cards/{0}.md".format(sid),
            "path": "staging/{0}.md".format(sid),
            "status": "staging",
            "approved_by": "",
            "approved_at": "",
            "frozen_at": "",
            "version": 1,
            "updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        records.append(record)
        _save_registry(records)
        added.append(record)
    return added


def _add_search_sources(question: str, records: list) -> list[dict]:
    """联网搜索并抓取前 3 条结果，写入 staging，返回证据片段。

    搜索引擎：Bing（国内可直达，零 key）。
    每条结果自动抓取正文前 3000 字符。
    """
    queries = [
        question,
        question + " 市场规模 行业报告 2025",
        question + " sleep market report",
    ]
    seen_urls = {record.get("url_or_path", "") for record in records}
    evidence: list[dict] = []
    fetched_count = 0

    for query in queries[:2]:  # 最多搜两次，避免太慢
        if fetched_count >= 5:
            break
        try:
            results = search_web(query, max_results=4)
        except Exception:                                   # noqa: BLE001
            continue
        for result in results:
            if fetched_count >= 5:
                break
            url = result.get("url", "")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            # 抓取正文
            try:
                text, page_title = fetch_page(url, timeout=10)
            except Exception:                               # noqa: BLE001
                text, page_title = None, ""
            if not text or len(text) < 200:
                continue
            fetched_count += 1
            sid = _next_id(records)
            source_dir = KB / "sources" / sid
            source_dir.mkdir(parents=True, exist_ok=True)
            (source_dir / "extracted.md").write_text(text, encoding="utf-8")
            # 优先用页面真实 <title>，次用搜索结果标题，再次用域名
            title = (page_title or result.get("title", "") or url.split("/")[2])[:120]
            publisher = result.get("source", "web") + " search"
            card = "\n".join([
                "# {0}".format(title),
                "",
                "- **source_id**: {0}".format(sid),
                "- **type**: web_search",
                "- **publisher**: {0}".format(publisher),
                "- **publish_date**: unknown",
                "- **ingest_date**: {0}".format(datetime.date.today().isoformat()),
                "- **url_or_path**: {0}".format(url),
                "- **evidence_level**: C",
                "- **topics**: []",
                "- **notes**: 联网搜索命中，自动抓取，待人工核验",
                "",
                "## 摘要",
                "",
                text[:800],
                "",
                "## 原文摘录",
                "",
                text[:3000],
            ])
            (KB / "cards" / (sid + ".md")).write_text(card, encoding="utf-8")
            (KB / "staging" / (sid + ".md")).write_text(text, encoding="utf-8")
            snippet = result.get("snippet", "")[:200]
            record = {
                "source_id": sid,
                "title": title,
                "type": "web_search",
                "publisher": publisher,
                "publish_date": "unknown",
                "ingest_date": datetime.date.today().isoformat(),
                "url_or_path": url,
                "domain": "成人睡眠健康",
                "theme": "联网搜索",
                "topics": [],
                "access": "public",
                "evidence_level": "C",
                "notes": "联网搜索命中（Bing），自动抓取，待人工核验",
                "raw_path": "",
                "extracted_path": "knowledge-agent/knowledge_base/sources/{0}/extracted.md".format(sid),
                "card_path": "knowledge-agent/knowledge_base/cards/{0}.md".format(sid),
                "path": "staging/{0}.md".format(sid),
                "status": "staging",
                "approved_by": "",
                "approved_at": "",
                "frozen_at": "",
                "version": 1,
                "updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            }
            records.append(record)
            _save_registry(records)
            evidence.append({
                "source_id": sid,
                "title": title,
                "evidence_level": "C",
                "type": "web_search",
                "file": "staging/{0}.md".format(sid),
                "text": ask_report.clip_text(text[:1000] if text else snippet, 500),
            })
    return evidence


def _topic_context() -> str:
    blocks = []
    for path in sorted(TOPICS.glob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        blocks.append("### {0}\n{1}".format(path.stem, ask_report.clip_text(text, 1600)))
    return "\n\n".join(blocks)


def _job_context(records: list) -> str:
    jobs = [record for record in records if record.get("type") == "job_post"]
    lines = []
    for record in jobs:
        lines.append("- [{0}] {1}（{2}，{3}，{4}）".format(
            record.get("source_id"), record.get("title"), record.get("publisher"),
            record.get("publish_date"), "、".join(record.get("topics", []))))
    return "\n".join(lines) or "（暂无招聘卡）"


def _source_context(records: list) -> list:
    """给模型与结果页用的证据片段：每个方向取 2 条 A/B 来源。"""
    evidence = []
    for code, _name, _desc in DIRECTIONS:
        picked = [r for r in records
                  if r.get("status") in ("frozen", "staging")
                  and code in r.get("topics", [])
                  and r.get("evidence_level") in ("A", "B")]
        for record in picked[:2]:
            path = KB / record.get("path", "")
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            evidence.append({
                "source_id": record.get("source_id"),
                "title": record.get("title", ""),
                "evidence_level": record.get("evidence_level", "C"),
                "type": record.get("type", "web"),
                "file": record.get("path", ""),
                "text": ask_report.clip_text(text, 500),
            })
    return evidence


def _prompt(question: str, topic_text: str, jobs_text: str, evidence: list) -> str:
    evidence_text = "\n\n".join(
        "[{0}]（{1} 级）{2}\n{3}".format(
            item["source_id"], item["evidence_level"], item["title"], item["text"])
        for item in evidence)
    return """你是成人睡眠健康行业调研报告撰写者。请写一份中文报告，地区默认中国，资料截止 2026-12。
场景：一家医疗健康机构希望了解开展成人睡眠健康服务所需的条件。

必须包含以下结构，且每个方向都要有“现状与证据 / 限制 / 代表岗位”：
# 成人睡眠健康行业调研报告
## 一、执行摘要
## 二、R&D：研究与开发
## 三、Clinics：临床诊疗与服务
## 四、Administration：管理与运营
## 五、Public Communication：公共传播与健康沟通
## 六、跨方向综合（技术如何进入服务、管理条件、公众沟通）
## 七、代表岗位汇总（4 个方向各 1 个）
## 八、来源与信息缺口

要求：
1. 只能使用下面给出的证据，不得补造数字、机构或结论；
2. 每条结论后用 [Sxxx] 标注来源；
3. 代表岗位写岗位名、机构、地区、日期、职责与能力；AD/PC 若缺少招聘样本，明确写“暂缺招聘样本，以下为基于机构材料的推断”；
4. 证据不足处直接写“证据不足”，不要猜测；
5. 报告面向课程答辩，语言简洁、分点，避免空话。

调研问题：{question}

【主题页】
{topic_text}

【招聘卡】
{jobs_text}

【证据片段】
{evidence_text}
""".format(question=question, topic_text=topic_text, jobs_text=jobs_text,
           evidence_text=evidence_text)


def _fallback(question: str, records: list) -> str:
    lines = ["# 成人睡眠健康行业调研报告", "",
             "> 规则汇总（未调用模型）；以下为知识库主题页与岗位卡的摘录。", ""]
    for code, name, desc in DIRECTIONS:
        lines.extend(["## {0}".format(name), "",
                      "方向范围：{0}".format(desc), ""])
        picked = [r for r in records if code in r.get("topics", [])][:3]
        for record in picked:
            lines.append("- [{0}] {1}".format(record.get("source_id"), record.get("title")))
        lines.append("")
    lines.extend(["## 代表岗位", ""])
    for record in [r for r in records if r.get("type") == "job_post"][:4]:
        lines.append("- [{0}] {1}（{2}）".format(
            record.get("source_id"), record.get("title"), record.get("publish_date")))
    lines.extend(["", "## 信息缺口", "",
                  "- 当前为规则汇总，未做跨方向推理；市场/政策数据仍需补充。", ""])
    return "\n".join(lines)


def generate(question: str, model: str = "") -> dict:
    records = _load_registry()
    _add_web_sources(records)
    search_evidence = _add_search_sources(question, records)
    records = _load_registry()
    topic_text = _topic_context()
    jobs_text = _job_context(records)
    evidence = _source_context(records)
    # 把联网搜索结果追加到证据列表末尾（标 C 级，排在本地 A/B 之后）
    evidence.extend(search_evidence)

    model_name = (model or "").strip() or ask_report.default_model()
    prompt = _prompt(question, topic_text, jobs_text, evidence)
    answer, used_llm = ask_report.chat(prompt, model_name, timeout=240)
    if not used_llm:
        answer = _fallback(question, records)

    lines = [answer, "", "## 附录：来源清单", "",
             "| 编号 | 等级 | 标题 | 类型 |", "| --- | --- | --- | --- |"]
    for record in records:
        if record.get("status") not in ("frozen", "staging"):
            continue
        lines.append("| {0} | {1} | {2} | {3} |".format(
            record.get("source_id"), record.get("evidence_level"),
            ask_report.clip_text(record.get("title", ""), 60), record.get("type")))
    lines.extend(["", "> 本报告由四方向模板生成；证据等级 A/B/C 见来源清单。",
                  "> 校验为规则抽检，不是独立复核。"])
    markdown = "\n".join(lines)

    OUTPUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    md_path = OUTPUT / "{0}_report.md".format(stamp)
    md_path.write_text(markdown, encoding="utf-8")
    pdf_path = ""
    try:
        from report_pdf import markdown_to_pdf
        pdf = OUTPUT / "{0}_report.pdf".format(stamp)
        markdown_to_pdf(markdown, pdf, title=question[:40])
        pdf_path = str(pdf)
    except Exception:                                       # noqa: BLE001
        pdf_path = ""

    mode = "industry"
    snapshot = ask_report._save_snapshot(
        question, answer, evidence, str(md_path), pdf_path, True, used_llm,
        "", model_name if used_llm else "")
    ask_report._append_history(
        question, mode, evidence, str(md_path), pdf_path, used_llm, "", snapshot,
        model_name if used_llm else "")
    return {
        "question": question,
        "answer": answer,
        "evidence": evidence,
        "markdown": markdown,
        "md_path": str(md_path),
        "pdf_path": pdf_path,
        "used_llm": used_llm,
        "industry": True,
        "pipeline": True,
        "model": model_name if used_llm else "",
    }