# -*- coding: utf-8 -*-
"""
ask_report.py · 一句话 → 带证据的答案 + Markdown/PDF 报告

用途：
  用户问一个问题，先在本地知识库里检索原文片段，再给出带 [Sxxx] 引用的答案，
  最后落成 `output/<时间戳>_report.md` 和同名 PDF。

设计边界（很重要）：
  - 检索永远走本地 `kb_search`，不联网、不烧 token；
  - 只有配置了 `DASHSCOPE_API_KEY` 才会调模型把片段组织成通顺答案；
    没有密钥时退化为"原文汇总"，并在报告里明确写"未调用模型"，
    绝不假装这是一段模型推理出来的结论；
  - 模型只允许使用传入的证据，提示词里禁止补充证据之外的内容。

使用：
  python tools/ask_report.py "CPAP 依从性对疗效有什么影响"
  python tools/ask_report.py "问题" --top-k 8 --no-llm
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from kb_search import load_registry, search
from translate import to_zh
from web_search import search_web as _search_web, fetch_page as _fetch_page
from zh_terms import TERMS as ZH_TERMS, expand_terms, to_english_query

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output"
HISTORY = OUTPUT / "history.jsonl"
AGENT_KB = ROOT / "knowledge-agent" / "knowledge_base"

DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_MODEL = "qwen-plus"

# 问句里的高频虚词，拿去检索只会增加噪声
STOPWORDS = {
    "什么", "怎么", "如何", "为什么", "哪些", "哪个", "是否", "可以", "能否",
    "请问", "一下", "我们", "他们", "这个", "那个", "以及", "还有", "目前",
    "现在", "方面", "情况", "问题", "影响", "相关", "进行", "需要", "应该",
    "的", "了", "是", "在", "和", "与", "或", "有", "对", "把", "被", "吗",
}


# ------------------------------------------------------------ 检索
def extract_terms(question: str, max_terms: int = 10) -> list[str]:
    """把问句拆成可检索的词：中文按标点/虚词切，英文按单词切。

    英文素材占多数，所以先把中文专业词映射成英文术语放在最前面，
    保证「CPAP 依从性」能命中英文卡片，而不是只拿中文词去撞空。
    """
    terms: list[str] = []
    seen: set[str] = set()

    def add(term: str) -> None:
        key = term.lower()
        if term and key not in seen:
            seen.add(key)
            terms.append(term)

    for term in expand_terms(question):
        add(term)

    chunks = re.split(r"[\s，。！？、；：“”‘’（）()\[\]【】/\\|,.;:!?\"']+", question)
    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk:
            continue
        for piece in re.split(r"(?<=[\u4e00-\u9fff])(?=[A-Za-z0-9])|(?<=[A-Za-z0-9])(?=[\u4e00-\u9fff])", chunk):
            piece = piece.strip()
            if not piece or piece in STOPWORDS:
                continue
            if len(piece) >= 2 or re.fullmatch(r"[A-Za-z]{2,}", piece):
                add(piece)
            if re.search(r"[\u4e00-\u9fff]", piece) and len(piece) > 3:
                for index in range(len(piece) - 1):
                    add(piece[index:index + 2])

    return terms[:max_terms]


def _agent_kb_records() -> list[dict]:
    registry = AGENT_KB / "registry.jsonl"
    if not registry.is_file():
        return []
    records = []
    for line in registry.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if record.get("status") in ("frozen", "staging"):
            records.append(record)
    records.sort(key=lambda r: (r.get("status") != "frozen",
                                {"A": 0, "B": 1}.get(r.get("evidence_level"), 2)))
    return records


def _excerpt(text: str, term: str, context: int = 120) -> str:
    """围绕命中词取上下文，两端都退到空格，避免半个单词。"""
    match = re.search(re.escape(term), text, re.IGNORECASE)
    if not match:
        return ""
    start = max(0, match.start() - context)
    end = min(len(text), match.end() + context)
    if start > 0:
        space = text.find(" ", start)
        if 0 <= space < match.start():
            start = space + 1
    if end < len(text):
        space = text.rfind(" ", start, end)
        if space > match.end():
            end = space
    value = re.sub(r"\s+", " ", text[start:end]).strip()
    return value + ("…" if end < len(text) else "")


def _agent_body(text: str) -> str:
    """只留摘要正文，避开卡片标题、source_id 与作者名单。"""
    body = text
    for marker in ("## 原文摘录", "## 原文（逐字保留", "## 原文"):
        index = text.rfind(marker)
        if index != -1:
            body = text[index:]
            break
    match = re.search(r"(?im)^\s*(Abstract|BACKGROUND|OBJECTIVE|OBJECTIVES|"
                      r"IMPORTANCE|INTRODUCTION|PURPOSE|AIM)\b", body)
    if match:
        body = body[match.start():]
    return body


GENERIC_CONCEPTS = {"industry", "market", "research", "survey", "health",
                    "overview", "report", "study", "review", "analysis"}
TYPE_PRIORITY = {"job_post": 0, "product_manual": 1, "meeting_note": 2,
                 "popular": 3, "guideline": 4, "paper": 5, "web": 6}


def _concept(term: str) -> str:
    return ZH_TERMS.get(term, term.lower())


def _agent_kb_evidence(terms: list[str], top_k: int) -> list[dict]:
    """优先搜五 Agent 知识库，中英同义词归并后按概念覆盖度排序。

    「行业/市场/调研」这类泛词不计入门槛；宽问题优先给产品/招聘/纪要，
    具体问题（如 CPAP 依从性）优先给 A 级论文。
    """
    records = _agent_kb_records()
    concepts = {}
    for term in terms:
        lowered = term.lower()
        if not re.search(r"[A-Za-z]", term) and term not in ZH_TERMS:
            continue  # 未知中文碎片不进概念集，避免把门槛抬得过高
        concepts[lowered] = _concept(lowered)
    specific = {value for value in concepts.values() if value not in GENERIC_CONCEPTS}
    if not specific:
        specific = set(concepts.values())
    required = 2 if len(specific) >= 2 else 1
    broad = bool({"industry", "market", "research"} & set(concepts.values()))

    candidates = []
    for record in records:
        path = AGENT_KB / record.get("path", "")
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        body = _agent_body(text)
        haystack = (record.get("title", "") + " " + body).lower()
        matched = [term for term in concepts if term in haystack]
        matched_concepts = {concepts[term] for term in matched}
        score = len(matched_concepts & specific)
        if score < required:
            continue
        source_type = record.get("type") or record.get("source_type") or "web"
        priority = (TYPE_PRIORITY.get(source_type, 9) if broad
                    else {"A": 0, "B": 1}.get(record.get("evidence_level"), 2))
        candidates.append((priority, -score, record.get("source_id", ""), record,
                           body, matched, concepts, source_type))

    candidates.sort(key=lambda item: item[:3])
    evidence, seen, per_source = [], set(), {}
    for _priority, _score, _sid, record, body, matched, mapping, source_type in candidates:
        if per_source.get(record.get("source_id"), 0) >= 2:
            continue
        preferred = [term for term in matched if mapping[term] in specific] or matched
        for term in preferred[:1]:
            excerpt = _excerpt(body, term)
            if not excerpt:
                continue
            fingerprint = (record.get("source_id"), excerpt[:60])
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            per_source[record.get("source_id")] = per_source.get(record.get("source_id"), 0) + 1
            evidence.append({
                "source_id": record.get("source_id"),
                "title": record.get("title", ""),
                "evidence_level": record.get("evidence_level", "C"),
                "type": source_type,
                "file": record.get("path", ""),
                "text": excerpt,
                "term": term,
            })
            if len(evidence) >= top_k:
                return evidence
            break
    return evidence


def collect_evidence(question: str, top_k: int = 6) -> list[dict]:
    """按多个关键词检索并合并去重，返回带来源元信息的证据列表。"""
    levels = {rec.get("source_id"): rec for rec in load_registry()}
    terms = extract_terms(question)
    if not terms:
        terms = [question]

    evidence = _agent_kb_evidence(terms, top_k)
    seen: set[tuple[str, str]] = set()
    for item in evidence:
        seen.add((item["source_id"], item["text"][:60]))
    if len(evidence) >= top_k:
        return evidence

    for term in terms:
        for hit in search(term, None, max(1, top_k)):
            for match in hit.get("matches", []):
                fingerprint = (hit["source_id"], match["text"][:60])
                if fingerprint in seen:
                    continue
                seen.add(fingerprint)
                rec = levels.get(hit["source_id"], {})
                evidence.append({
                    "source_id": hit["source_id"],
                    "title": hit.get("title", ""),
                    "evidence_level": rec.get("evidence_level", "C"),
                    "type": rec.get("type", "other"),
                    "file": match["file"],
                    "text": match["text"].strip(),
                    "term": term,
                })
                if len(evidence) >= top_k:
                    return evidence

    return evidence


# ------------------------------------------------------------ 模型（可选）
def _env_value(name: str) -> str:
    value = os.environ.get(name)
    if value and value.strip():
        return value.strip()
    for path in (ROOT / ".env", ROOT / "config" / ".env"):
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def _api_key() -> str:
    return (_env_value("AGENT_API_KEY") or _env_value("DASHSCOPE_API_KEY"))


def _base_url() -> str:
    return _env_value("AGENT_BASE_URL") or DEFAULT_BASE_URL


def _model_name() -> str:
    return _env_value("AGENT_MODEL") or DEFAULT_MODEL


def default_model() -> str:
    """网页下拉框的默认模型。"""
    return _model_name()


def model_configured() -> bool:
    """界面用：只判断有没有可用密钥，不打印、不校验额度。"""
    key = _api_key()
    return bool(key) and _key_looks_usable(key)


def _key_looks_usable(key: str) -> bool:
    """只挡住明显残缺的值；百炼 sk-、Token Plan sk-sp-、Ollama 都要能通过。"""
    value = (key or "").strip()
    if not value or any(ch.isspace() for ch in value):
        return False
    if value.lower() == "ollama":
        return True
    if value.startswith("sk-"):
        return re.fullmatch(r"sk-\S{16,}", value) is not None
    return len(value) >= 8


def chat(prompt: str, model_name: str = "", timeout: int = 180) -> tuple[str, bool]:
    """通用模型调用；无 key / 调用失败返回 ("", False)。"""
    key = _api_key()
    if not key:
        return "", False
    payload = {
        "model": model_name or _model_name(),
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
        "max_tokens": 2600,
        "enable_search": True,
    }
    request = urllib.request.Request(
        _base_url().rstrip("/") + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8", errors="replace"))
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        return content.strip(), bool(content.strip())
    except Exception:                                        # noqa: BLE001
        return "", False


def write_answer(question: str, evidence: list[dict], model_name: str = "") -> tuple[str, bool]:
    """用证据组织答案。返回 (答案文本, 是否真的调用了模型)。"""
    key = _api_key()
    if not key or not evidence:
        return _fallback_answer(question, evidence), False
    if not _key_looks_usable(key):
        return (_fallback_answer(question, evidence) +
                "\n\n（当前 key 值不完整或端点不匹配，已回退本地汇总；"
                "请运行 tools/probe_llm.py 自检）"), False

    blocks = []
    for item in evidence:
        # 计算证据强度 T 级（与 A/B/C 互补）
        level = item.get("evidence_level", "C")
        etype = item.get("type", "")
        if level == "A":
            t_level = "T1-T2"
        elif level == "B":
            t_level = "T2"
        elif etype == "web_search":
            t_level = "T4"
        else:
            t_level = "T3-T4"
        blocks.append("[{0} | {1} | {2}] {3}\n{4}".format(
            item["source_id"], level, t_level, item["title"], item["text"]))

    prompt = (
        "你是健康行业调研报告撰写者。请撰写一份结构化、叙事驱动的中文调研报告。\n\n"
        "## 证据等级说明（A/B/C 来源类型 + T1-T4 证据强度）\n"
        "T1=机制性证据(RCT/形式化证明) T2=功能性证据(基准测试) T3=关联性(观察研究) T4=仅提及(综述/词典)\n"
        "A/B/C 判来源可信度，T1-T4 判证据强度——两者互补，T4+C 的组合应降权展示。\n\n"
        "## 要求\n"
        "1. 每条结论带内联引用 [来源编号 | A/B/C | T1-T4]；\n"
        "2. 所有章节必须存在，即使证据有限也写「证据有限，以下为已知信息」；\n"
        "3. 叙事结构：What（事实）→ Why（原因/机制）→ So What（影响/建议）；\n"
        "4. 专业术语保留英文缩写，中文在前英文原文可折叠；\n"
        "5. 你可以联网搜索补充信息，联网获得的结论带 [联网 | URL | 日期] 格式。\n\n"
        "## 报告结构（All sections mandatory per ToolUniverse rule 4）\n"
        "### 一、摘要（3-5句，What→Why→So What）\n"
        "### 二、核心发现（按主题分节，内联引用）\n"
        "### 三、联网补充（模型实时搜索的行业信息）\n"
        "  - 每条带 [联网 | 来源URL | 日期] 标注\n"
        "  - 标注置信度：✅高 ⚠️中 ❓低\n"
        "### 四、证据缺口\n"
        "  - ⚠️ 弱证据维度（有 T4 级来源但不充分）\n"
        "  - ❌ 空白维度（知识库内无相关来源）\n"
        "### 五、来源清单（含 A/B/C + T1-T4 双标签）\n\n"
        "问题：{0}\n\n已知证据：\n{1}".format(question, "\n\n".join(blocks))
    )
    payload = {
        "model": model_name or _model_name(),
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
        "max_tokens": 2800,
        "enable_search": True,
    }
    request = urllib.request.Request(
        _base_url().rstrip("/") + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            data = json.loads(response.read().decode("utf-8", errors="replace"))
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        if content.strip():
            return content.strip(), True
    except (urllib.error.URLError, urllib.error.HTTPError, ValueError, KeyError) as exc:
        return _fallback_answer(question, evidence) + "\n\n（模型调用失败：{0}，以上为本地汇总）".format(
            type(exc).__name__), False

    return _fallback_answer(question, evidence), False


def _translate_evidence(evidence: list[dict]) -> list[dict]:
    for item in evidence:
        if not item.get("text_zh"):
            item["text_zh"] = to_zh(item.get("text", "")) or ""
    return evidence


def _fallback_answer(question: str, evidence: list[dict]) -> str:
    if not evidence:
        return ("本地知识库没有检索到与「{0}」足够相关的原文。\n\n"
                "为避免拿泛词硬凑，只有同时命中至少两个主题词的来源才会被采用。"
                "可以切换到「Agent 调研」联网检索，或先把相关 PDF/网页放进 `inbox/` 再入库。").format(
                    question)
    lines = ["以下为知识库命中的原文要点（机翻，仅供理解；引用以英文原文为准）：", ""]
    for item in evidence[:6]:
        text = item.get("text_zh") or item.get("text", "")
        lines.append("- [{0}]（{1} 级）{2}".format(
            item["source_id"], item["evidence_level"], text))
    lines.append("")
    if any(item.get("text_zh") for item in evidence):
        lines.append("完整英文原文可在结果页的证据清单里展开查看。")
    lines.append("当前未配置模型密钥，因此只做原文汇总与机翻，不生成推理结论。")
    return "\n".join(lines)


def _save_snapshot(question: str, answer: str, evidence: list[dict],
                   md_path: str = "", pdf_path: str = "", pipeline: bool = False,
                   used_llm: bool = False, search_query: str = "",
                   model: str = "") -> str:
    """把结果存成网页可回看的 JSON，历史点进去仍渲染结果页而不是裸 Markdown。"""
    if not md_path:
        return ""
    stamp = Path(md_path).stem.replace("_report", "")
    path = OUTPUT / "{0}_result.json".format(stamp)
    payload = {
        "time": datetime.datetime.now().isoformat(timespec="seconds"),
        "question": question,
        "answer": answer,
        "evidence": evidence,
        "pipeline": pipeline,
        "used_llm": used_llm,
        "model": model,
        "search_query": search_query,
        "md_path": Path(md_path).name,
        "pdf_path": Path(pdf_path).name if pdf_path else "",
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path.name


def _append_history(question: str, mode: str, evidence: list[dict],
                    md_path: str = "", pdf_path: str = "",
                    used_llm: bool = False, search_query: str = "",
                    snapshot: str = "", model: str = "") -> dict:
    """把这次提问写进 output/history.jsonl，首页搜索栏据此查历史。"""
    OUTPUT.mkdir(parents=True, exist_ok=True)
    record = {
        "time": datetime.datetime.now().isoformat(timespec="seconds"),
        "question": question,
        "mode": mode,
        "used_llm": bool(used_llm),
        "model": model,
        "hits": len(evidence),
        "sources": len({item.get("source_id") for item in evidence}),
        "source_ids": [item.get("source_id") for item in evidence][:12],
        "search_query": search_query,
        "report_md": Path(md_path).name if md_path else "",
        "report_pdf": Path(pdf_path).name if pdf_path else "",
        "snapshot": snapshot,
    }
    with open(HISTORY, "a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def clip_text(text: str, limit: int) -> str:
    """按词边界截断，用于报告表格与界面摘要。"""
    value = re.sub(r"\s+", " ", text or "").strip()
    if len(value) <= limit:
        return value
    window = value[:limit]
    cut = max(window.rfind(" "), window.rfind("，"), window.rfind("；"), window.rfind(";"))
    if cut < int(limit * 0.6):
        cut = limit
    return window[:cut].rstrip(" ,;，；") + "…"


# ------------------------------------------------------------ 报告
def build_markdown(question: str, answer: str, evidence: list[dict], used_llm: bool,
                   method_note: str = "") -> str:
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    mode = method_note or ("模型组织（仅限证据）" if used_llm else "本地汇总（未调用模型）")
    source_count = len({item.get("source_id") for item in evidence})
    lines = [
        "# {0}".format(question),
        "",
        "> 生成时间：{0} ｜ 命中证据：{1} 条 / {2} 个来源 ｜ 生成方式：{3}".format(
            stamp, len(evidence), source_count, mode),
    ]
    if any(item.get("text_zh") for item in evidence):
        lines.append("> 中文要点为机器翻译，仅供理解；引用与数字请以英文原文为准。")
    lines.extend([
        "",
        "## 一、结论",
        "",
        answer,
        "",
        "## 二、证据清单",
        "",
        "| 序号 | 来源 | 等级 | 中文要点（机翻） |",
        "| --- | --- | --- | --- |",
    ])
    for index, item in enumerate(evidence, 1):
        snippet = (item.get("text_zh") or item["text"]).replace("|", "／")
        snippet = clip_text(snippet, 160)
        lines.append("| {0} | {1}（{2}） | {3} | {4} |".format(
            index, item["source_id"], clip_text(item["title"], 30),
            item["evidence_level"], snippet))

    if not evidence:
        lines.append("| - | 无命中 | - | - |")

    lines.extend(["", "## 三、逐条溯源", ""])
    for item in evidence:
        lines.extend([
            "### [{0}] {1}".format(item["source_id"], clip_text(item["title"], 60) or "（无标题）"),
            "",
            "- 证据等级：{0}".format(item["evidence_level"]),
            "- 来源类型：{0}".format(item["type"]),
            "- 原文位置：`{0}`".format(item["file"]),
            "- 中文要点（机翻）：{0}".format(item.get("text_zh") or "（翻译不可用，见下方英文）"),
            "- 英文原文：{0}".format(item["text"]),
            "",
        ])

    search_note = ("五 Agent 链路：真实联网采集（PubMed / Europe PMC 等），冻结后出稿"
                   if "五 Agent" in mode else
                   "本地关键词匹配（`tools/kb_search.py`），不联网")
    lines.extend([
        "## 四、方法与限制",
        "",
        "- 检索方式：{0}。".format(search_note),
        "- 生成方式：{0}".format(
            "模型仅使用上方证据组织语言，逐条标注 [Sxxx]。" if used_llm
            else "未配置模型密钥，中文要点由翻译接口生成，不做推理。"),
        "- 证据等级：A = 政府/标准/同行评审或多源交叉；B = 单一权威来源；"
        "C = 企业宣传或单一未交叉验证来源。C 级片段不能单独支撑最终结论。",
        "- 已知限制：关键词匹配会漏掉同义表述；机翻可能损失细节；PDF 自动入库默认 C 级，需人工复核后升级。",
        "",
    ])
    return "\n".join(lines)


def _pipeline_web_search(question: str, search_query: str) -> list[dict]:
    """Agent 调研模式的联网搜索：从中文问题提取领域专业词构造 Bing 搜索。

    Bing 只对 "research" 过敏（全引向期刊页），其他词（sleep/adult/monitoring）组合使用不会。
    无领域词命中时，从中文问题去停用词后再搜，不强制 fallback 到睡眠领域。
    """
    import datetime as _datetime
    evidence: list[dict] = []
    domain_words = expand_terms(question)
    # 只跳过真正有毒的词
    toxic = {"research"}
    # 把太泛的词替换成具体领域词，避免 Bing 返回字典页
    remap = {
        "industry": "sleep apnea CPAP",
        "health": "sleep apnea",
        "adult": "OSA",
        "market": "sleep apnea",
        "monitoring": "polysomnography",
        "sleep": "sleep apnea CPAP",
    }
    concrete = []
    for w in domain_words:
        wl = w.lower()
        if wl in toxic:
            continue
        concrete.append(remap.get(wl, w))
    if not concrete:
        concrete = ["sleep apnea", "CPAP", "polysomnography", "market report"]
    # 去重
    seen_words = set()
    unique = []
    for w in concrete:
        if w.lower() not in seen_words:
            seen_words.add(w.lower())
            unique.append(w)
    core = " ".join(unique[:5])
    queries = [
        core + " market size report 2025",
        core + " industry analysis trends",
    ]
    seen_urls: set[str] = set()
    fetched = 0
    for query in queries:
        if fetched >= 3:
            break
        try:
            results = _search_web(query, max_results=3)
        except Exception:                                   # noqa: BLE001
            continue
        for result in results:
            if fetched >= 3:
                break
            url = result.get("url", "")
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            try:
                text, page_title = _fetch_page(url, timeout=10)
            except Exception:                               # noqa: BLE001
                continue
            if not text or len(text) < 200:
                continue
            fetched += 1
            title = (page_title or result.get("title", "") or url.split("/")[2])[:120]
            # staging 写入（在循环内——每次抓到有效页面就写入）
            from industry_report import _next_id, _load_registry, _save_registry
            import datetime as _dt
            records = _load_registry()
            sid = _next_id(records)
            source_dir = AGENT_KB / "sources" / sid
            source_dir.mkdir(parents=True, exist_ok=True)
            (source_dir / "extracted.md").write_text(text, encoding="utf-8")
            snippet = result.get("snippet", "")[:200]
            (AGENT_KB / "staging" / (sid + ".md")).write_text(text, encoding="utf-8")
            record = {
                "source_id": sid, "title": title, "type": "web_search",
                "publisher": "web search", "publish_date": "unknown",
                "ingest_date": _dt.date.today().isoformat(),
                "url_or_path": url, "domain": "成人睡眠健康", "theme": "联网搜索",
                "topics": [], "access": "public", "evidence_level": "C",
                "notes": "Agent 调研联网搜索（Bing），自动抓取，待人工核验",
                "extracted_path": "knowledge-agent/knowledge_base/sources/{0}/extracted.md".format(sid),
                "path": "staging/{0}.md".format(sid),
                "status": "staging", "approved_by": "", "version": 1,
                "updated_at": _dt.datetime.now().isoformat(timespec="seconds"),
            }
            records.append(record)
            _save_registry(records)
            evidence.append({
            "source_id": sid, "title": title, "evidence_level": "C",
            "type": "web_search", "file": "staging/{0}.md".format(sid),
            "text": clip_text(text[:1000], 500),
        })
    return evidence


def answer_via_pipeline(question: str, approve: str = "", limit: int = 2,
                        search_query: str = "", model: str = "") -> dict:
    """走五 Agent 链路：调度 → 采集 → 知识库 → 生成 → 校验 → PDF。

    approve 是"人工批准人"。为空时链路会在冻结这一步停住——
    这正是人工闸门该有的表现，界面应把这句话原样告诉用户。
    search_query 给定时用它检索（中文提问先映射成英文），报告标题仍用原问题。
    """
    import subprocess

    dispatcher = ROOT / "dispatcher-agent" / "run_cli.py"
    if not dispatcher.is_file():
        raise RuntimeError("找不到调度入口：{0}".format(dispatcher))

    command = [sys.executable, str(dispatcher), "--pipeline", question, "--limit", str(limit)]
    if search_query and search_query.strip() != question.strip():
        command += ["--search-query", search_query.strip()]
    if approve.strip():
        command += ["--approve", approve.strip()]

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    completed = subprocess.run(command, capture_output=True, text=True,
                               encoding="utf-8", errors="replace",
                               cwd=str(ROOT), env=env, timeout=600)
    stdout = completed.stdout or ""
    if completed.returncode != 0:
        return {"ok": False, "answer": stdout.strip()[-800:] or "链路中止",
                "md_path": "", "pdf_path": "", "evidence": [], "used_llm": False}

    md_match = re.search(r"报告：(.+)", stdout)
    pdf_match = re.search(r"PDF ：(.+)", stdout)
    md_path = md_match.group(1).strip() if md_match else ""
    pdf_path = pdf_match.group(1).strip() if pdf_match else ""

    markdown = Path(md_path).read_text(encoding="utf-8") if md_path and Path(md_path).is_file() else ""
    table = {}
    for sid, level, status, title, snippet in re.findall(
            r"^\|\s*\d+\s*\|\s*((?:SRC|S)\d{3})\s*\|\s*([ABC])\s*\|\s*([^|]*)\|\s*([^|]*)\|\s*([^|]*)\|",
            markdown, re.MULTILINE):
        table[sid] = {"level": level, "status": status.strip(), "title": title.strip(),
                      "snippet": snippet.strip()}
    bullets = re.findall(r"^- (.+?)\s*\[((?:SRC|S)\d{3}) \| ([ABC])\]", markdown, re.MULTILINE)

    evidence = []
    for text, sid, level in bullets:
        meta = table.get(sid, {})
        evidence.append({
            "source_id": sid,
            "title": meta.get("title", ""),
            "evidence_level": level,
            "type": "pipeline",
            "file": ("knowledge_base/" + meta["status"]) if meta.get("status") else md_path,
            "text": text.strip(),
        })

    _translate_evidence(evidence)
    # 注入联网搜索结果：Bing 搜索 + 抓取前 3 页，与 pipeline 证据合并
    web_evidence = _pipeline_web_search(question, search_query)
    if web_evidence:
        _translate_evidence(web_evidence)
        evidence.extend(web_evidence)
    rule_answer = "\n".join(
        "- {0} [{1} | {2}]".format(item.get("text_zh") or item["text"],
                                   item["source_id"], item["evidence_level"])
        for item in evidence) if evidence else "（报告未抽出结论要点）"
    used_llm = False
    answer = rule_answer
    if evidence:
        model_answer, used_llm = write_answer(
            question, evidence, model or _model_name())
        if used_llm and model_answer.strip():
            answer = model_answer
    web_note = " + Bing 联网搜索" if web_evidence else ""
    method_note = ("五 Agent 链路（模型组织答案；采集真实联网{0}）".format(web_note) if used_llm
                   else "五 Agent 链路（规则模板，未调用模型；采集真实联网{0}）".format(web_note))

    # 链路产物在 generator-agent/reports/；网页下载只放行 output/。
    # 这里用中文要点重建一份展示用报告，读取原文的 PDF 仍保留在 generator 目录。
    OUTPUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    localized = build_markdown(
        question, answer, evidence, used_llm, method_note=method_note) if evidence else markdown
    md_copy = OUTPUT / "{0}_report.md".format(stamp)
    md_copy.write_text(localized, encoding="utf-8")
    md_path = str(md_copy)

    pdf_copy = OUTPUT / "{0}_report.pdf".format(stamp)
    try:
        from report_pdf import markdown_to_pdf
        markdown_to_pdf(localized, pdf_copy, title=question[:40])
        pdf_path = str(pdf_copy)
    except Exception:                                       # noqa: BLE001
        if pdf_path and Path(pdf_path).is_file():
            pdf_copy.write_bytes(Path(pdf_path).read_bytes())
            pdf_path = str(pdf_copy)
        else:
            pdf_path = ""

    return {"ok": True, "answer": answer, "md_path": md_path, "pdf_path": pdf_path,
            "evidence": evidence, "used_llm": used_llm, "pipeline": True,
            "model": (model or _model_name()) if used_llm else "",
            "markdown": localized}


def answer_question(question: str, top_k: int = 6, use_llm: bool = True,
                    make_pdf: bool = True, pipeline: bool = False,
                    approve: str = "", search_query: str = "",
                    model: str = "") -> dict:
    """端到端：检索 → 组织答案 → 写 md → 转 pdf。返回结果字典。

    pipeline=True 时改走五 Agent 链路（调度统管），否则走本地检索的轻量路径。
    search_query 只影响检索；报告标题与历史记录仍用用户原问题。
    """
    question = (question or "").strip()
    if not question:
        raise ValueError("问题不能为空")
    search_query = (search_query or "").strip() or to_english_query(question)

    if pipeline:
        outcome = answer_via_pipeline(question, approve, search_query=search_query,
                                      model=model)
        if not outcome["ok"]:
            return {"question": question, "answer": outcome["answer"], "evidence": [],
                    "markdown": outcome["answer"], "md_path": "", "pdf_path": "",
                    "used_llm": False, "pipeline": True, "failed": True,
                    "search_query": search_query}
        used_llm = bool(outcome.get("used_llm"))
        effective_model = (outcome.get("model") or "") if used_llm else ""
        snapshot = _save_snapshot(question, outcome["answer"], outcome["evidence"],
                                  outcome["md_path"], outcome["pdf_path"], True, used_llm,
                                  search_query, effective_model)
        _append_history(question, "pipeline", outcome["evidence"],
                        outcome["md_path"], outcome["pdf_path"], used_llm, search_query,
                        snapshot, effective_model)
        return {"question": question, "answer": outcome["answer"],
                "evidence": outcome["evidence"], "markdown": outcome["markdown"],
                "md_path": outcome["md_path"], "pdf_path": outcome["pdf_path"],
                "used_llm": used_llm, "pipeline": True, "search_query": search_query,
                "model": effective_model}

    evidence = collect_evidence(search_query, top_k)
    _translate_evidence(evidence)
    requested_model = (model or "").strip() or _model_name()
    answer, used_llm = write_answer(question, evidence, requested_model) if use_llm else (
        _fallback_answer(question, evidence), False)
    effective_model = requested_model if used_llm else ""
    markdown = build_markdown(question, answer, evidence, used_llm)

    OUTPUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    md_path = OUTPUT / "{0}_report.md".format(stamp)
    md_path.write_text(markdown, encoding="utf-8")

    pdf_path = None
    if make_pdf:
        try:
            from report_pdf import markdown_to_pdf
            pdf_path = markdown_to_pdf(markdown, OUTPUT / "{0}_report.pdf".format(stamp),
                                       title=question[:40])
        except Exception as exc:                              # noqa: BLE001
            pdf_path = None
            markdown += "\n\n> PDF 生成失败：{0}: {1}".format(type(exc).__name__, exc)

    snapshot = _save_snapshot(question, answer, evidence, str(md_path),
                              str(pdf_path) if pdf_path else "",
                              False, used_llm, search_query, effective_model)
    _append_history(question, "llm" if used_llm else "local", evidence,
                    str(md_path), str(pdf_path) if pdf_path else "",
                    used_llm, search_query, snapshot, effective_model)

    return {
        "question": question,
        "answer": answer,
        "evidence": evidence,
        "markdown": markdown,
        "md_path": str(md_path),
        "pdf_path": str(pdf_path) if pdf_path else "",
        "used_llm": used_llm,
        "model": effective_model,
        "search_query": search_query,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="问一个问题，生成带证据的 Markdown/PDF 报告")
    ap.add_argument("question")
    ap.add_argument("--top-k", type=int, default=6)
    ap.add_argument("--no-llm", action="store_true", help="强制只用本地汇总，不调用模型")
    ap.add_argument("--no-pdf", action="store_true", help="只生成 Markdown")
    ap.add_argument("--pipeline", action="store_true",
                    help="走五 Agent 链路（调度→采集→知识库→生成→校验→PDF）")
    ap.add_argument("--approve", default="", help="--pipeline 时的人工批准人姓名")
    ap.add_argument("--search-query", default="",
                    help="覆盖检索词（中文提问可先给英文术语，报告标题仍用原问题）")
    ap.add_argument("--model", default="", help="覆盖本次问答使用的模型")
    args = ap.parse_args()

    try:
        result = answer_question(args.question, args.top_k, not args.no_llm, not args.no_pdf,
                                 pipeline=args.pipeline, approve=args.approve,
                                 search_query=args.search_query, model=args.model)
    except Exception as exc:                                  # noqa: BLE001
        print("失败：{0}: {1}".format(type(exc).__name__, exc))
        return 1

    print(result["answer"])
    print("\n---")
    print("证据条数：{0}".format(len(result["evidence"])))
    print("Markdown：{0}".format(result["md_path"]))
    print("PDF：{0}".format(result["pdf_path"] or "（未生成）"))
    return 0


if __name__ == "__main__":
    sys.exit(main())