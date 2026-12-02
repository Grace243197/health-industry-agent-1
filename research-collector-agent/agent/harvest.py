# -*- coding: utf-8 -*-
"""
harvest.py · 脚本模式采集（不依赖模型）

为什么需要它：
  离线假模型只会"点一次工具"，不会自己写来源卡。没有 API key 时，
  整条链路就没有素材可入库。--harvest 用确定性流程补上这一段：
  检索 → 抓原文 → 按来源卡格式落盘，产出与模型模式相同结构的文件。

它不总结、不改写，只摘录原文；判级与冻结仍由下游知识库 Agent 负责。
"""

from __future__ import annotations

import datetime
import re
import urllib.parse
import urllib.request
from pathlib import Path

from . import search as search_router
from .tools import fetch_url

CORPORATE_HINTS = ("宣传", "新闻", "官网", "产品", "发布", "营销")
EXCERPT_CHARS = 4000
PUBMED_RE = re.compile(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)")
WALL_HINTS = ("cookies must be enabled", "enable cookies", "access denied",
              "403 forbidden", "captcha")
URL_LINE_RE = re.compile(r"^\s*-\s*url_or_path\s*[:：]\s*(\S+)",
                         re.MULTILINE | re.IGNORECASE)
ID_LINE_RE = re.compile(r"^\s*-\s*source_id\s*[:：]\s*((?:SRC|S)\d+)",
                        re.MULTILINE | re.IGNORECASE)


ABSTRACT_START_RE = re.compile(
    r"(?im)^\s*(BACKGROUND|OBJECTIVE|OBJECTIVES|IMPORTANCE|INTRODUCTION|PURPOSE|"
    r"AIM|CONTEXT|RATIONALE)\s*:")


def _trim_to_abstract(text: str) -> str:
    """PubMed 的 efetch 先列作者/协作组；从结构化摘要标签开始截，避免摘要被挤掉。"""
    match = ABSTRACT_START_RE.search(text)
    if match:
        return text[match.start():].strip()
    return text.strip()


def _pubmed_abstract(pmid: str, timeout: int):
    """PubMed 网页对脚本会返回 cookie 墙，改走官方 E-utilities 取摘要原文。"""
    query = urllib.parse.urlencode({
        "db": "pubmed", "id": pmid, "rettype": "abstract", "retmode": "text"})
    url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?" + query
    request = urllib.request.Request(
        url, headers={"User-Agent": "sleep-research-agent/3.0 (+student project)"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        text = response.read().decode("utf-8", errors="replace")
    if len(text.strip()) < 100:
        raise ValueError("E-utilities 没有返回摘要")
    return {"url": "https://pubmed.ncbi.nlm.nih.gov/{0}/".format(pmid),
            "kind": "PubMed 摘要", "text": _trim_to_abstract(text),
            "fetched_at": _now()}


def _now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _fetch(item, timeout):
    """优先按来源类型选抓取方式；抓到反爬墙就判失败，绝不把墙页当原文。"""
    url = item.get("url", "")
    match = PUBMED_RE.search(url)
    if match:
        return _pubmed_abstract(match.group(1), timeout)
    if "openalex.org" in url:
        raise ValueError("OpenAlex 页面只有元数据，没有原文，跳过")

    fetched = fetch_url(url, timeout=timeout)
    lowered = fetched["text"][:400].lower()
    if len(fetched["text"].strip()) < 200:
        raise ValueError("正文过短（{0} 字符），疑似元数据页或反爬墙，未入库".format(
            len(fetched["text"].strip())))
    if any(h in lowered for h in WALL_HINTS):
        raise ValueError("被网站反爬拦截（cookie wall），未取得原文")
    return fetched


def _next_id(sources_dir: Path) -> str:
    max_n = 0
    for path in sources_dir.glob("SRC*.md"):
        match = re.match(r"SRC(\d+)", path.stem)
        if match:
            max_n = max(max_n, int(match.group(1)))
    return "SRC{0:03d}".format(max_n + 1)


def _looks_corporate(title: str, url: str) -> bool:
    blob = (title + " " + url).lower()
    return any(hint in blob for hint in CORPORATE_HINTS)


def normalize_url(url: str) -> str:
    """URL 去重键：忽略大小写站点、末尾斜杠和查询串，PMID/DOI 归一。"""
    value = (url or "").strip()
    if not value:
        return ""
    match = re.search(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", value)
    if match:
        return "pmid:" + match.group(1)
    match = re.search(r"europepmc\.org/article/MED/(\d+)", value)
    if match:
        return "pmid:" + match.group(1)
    match = re.search(r"doi\.org/(10\.\S+)", value)
    if match:
        return "doi:" + match.group(1).lower()
    parsed = urllib.parse.urlsplit(value)
    host = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    return (host + path) if host else value.lower()


def known_urls(sources_dir: Path) -> dict:
    """已有来源卡里的 URL → source_id，用于跨轮去重。"""
    known = {}
    for path in sorted(Path(sources_dir).glob("SRC*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        url_match = URL_LINE_RE.search(text)
        if not url_match:
            continue
        id_match = ID_LINE_RE.search(text)
        known[normalize_url(url_match.group(1))] = (
            id_match.group(1) if id_match else path.stem)
    return known


def harvest(config, query: str, limit: int = 3) -> dict:
    """检索 + 抓取 + 写来源卡。

    返回 {"cards", "failed", "duplicates", "search_errors"}；同一 URL/PMID
    已存在时不再新建编号，记入 duplicates。
    """
    sources_dir = Path(config.workspace)
    sources_dir.mkdir(parents=True, exist_ok=True)

    results, search_errors = search_router.run(
        query, max(limit * 2, 4), config.search_backend, config.search_timeout,
        api_key=config.api_key, model=config.model)

    known = known_urls(sources_dir)
    cards, failed, duplicates = [], [], []
    for item in results:
        if len(cards) >= limit:
            break
        url = item.get("url", "")
        key = normalize_url(url)
        if key and key in known:
            duplicates.append({"url": url, "existing": known[key]})
            continue
        try:
            fetched = _fetch(item, config.search_timeout)
        except Exception as exc:                                  # noqa: BLE001
            failed.append({"url": url, "reason": "{0}: {1}".format(
                type(exc).__name__, str(exc)[:120])})
            continue

        key = normalize_url(fetched["url"])
        if key and key in known:
            duplicates.append({"url": fetched["url"], "existing": known[key]})
            continue

        sid = _next_id(sources_dir)
        title = (item.get("title") or fetched["url"]).strip()
        corporate = "true" if _looks_corporate(title, fetched["url"]) else "false"
        excerpt = fetched["text"][:EXCERPT_CHARS].replace("\n\n", "\n").strip()

        card = "\n".join([
            "# {0}".format(title),
            "",
            "- source_id: {0}".format(sid),
            "- title: {0}".format(title),
            "- source_type: {0}".format("pdf" if fetched["kind"] == "PDF" else "web"),
            "- url_or_path: {0}".format(fetched["url"]),
            "- fetched_at: {0}".format(fetched["fetched_at"]),
            "- is_corporate_material: {0}".format(corporate),
            "- discovered_by: {0}".format(item.get("api", "unknown")),
            "- note: 脚本模式采集，证据等级待知识库初判与人工核定",
            "",
            "## 原文摘录（逐字，未改写）",
            "",
            excerpt or "（正文为空）",
            "",
        ])
        path = sources_dir / "{0}.md".format(sid)
        path.write_text(card, encoding="utf-8")
        known[key] = sid
        cards.append({"source_id": sid, "title": title, "url": fetched["url"],
                      "chars": len(fetched["text"]), "path": str(path)})

    return {"cards": cards, "failed": failed, "duplicates": duplicates,
            "search_errors": search_errors}