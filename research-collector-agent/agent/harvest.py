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
            "kind": "PubMed 摘要", "text": text,
            "fetched_at": _now()}


def _now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _fetch(item, timeout):
    """优先按来源类型选抓取方式；抓到反爬墙就判失败，绝不把墙页当原文。"""
    url = item.get("url", "")
    match = PUBMED_RE.search(url)
    if match:
        return _pubmed_abstract(match.group(1), timeout)

    fetched = fetch_url(url, timeout=timeout)
    lowered = fetched["text"][:400].lower()
    if len(fetched["text"].strip()) < 200 and any(h in lowered for h in WALL_HINTS):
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


def harvest(config, query: str, limit: int = 3) -> dict:
    """检索 + 抓取 + 写来源卡。返回 {"cards": [...], "failed": [...], "search_errors": [...]}"""
    sources_dir = Path(config.workspace)
    sources_dir.mkdir(parents=True, exist_ok=True)

    results, search_errors = search_router.run(
        query, max(limit * 2, 4), config.search_backend, config.search_timeout,
        api_key=config.api_key, model=config.model)

    cards, failed = [], []
    for item in results:
        if len(cards) >= limit:
            break
        url = item.get("url", "")
        try:
            fetched = _fetch(item, config.search_timeout)
        except Exception as exc:                                  # noqa: BLE001
            failed.append({"url": url, "reason": "{0}: {1}".format(
                type(exc).__name__, str(exc)[:120])})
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
        cards.append({"source_id": sid, "title": title, "url": fetched["url"],
                      "chars": len(fetched["text"]), "path": str(path)})

    return {"cards": cards, "failed": failed, "search_errors": search_errors}