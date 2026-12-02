# -*- coding: utf-8 -*-
"""
web_search.py · 通用网页搜索（零 API key，零费用）

后端策略（按优先级）：
  1. Bing HTML 抓取 —— 国内网络通常可直达，无需 key
  2. ddgs 库（DuckDuckGo）—— 需 pip install ddgs，网络通时可用

用法：
  from web_search import search_web
  results = search_web("sleep apnea CPAP compliance", max_results=5)
  # 返回 [{"title": ..., "url": ..., "snippet": ..., "source": "bing"}, ...]
"""

from __future__ import annotations

import html as _html
import re
import ssl
import urllib.parse
import urllib.request

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
TIMEOUT = 12


def _bing_html(query: str, max_results: int = 5) -> list[dict]:
    """从 Bing 搜索结果页提取标题、URL、摘要。"""
    url = "https://www.bing.com/search?q={0}&count={1}".format(
        urllib.parse.quote(query), max_results)
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception:
        return []

    results: list[dict] = []

    # 方案一：匹配 <li class="b_algo"> 块
    blocks = re.findall(r'(?is)<li\s+class="b_algo"[^>]*>(.*?)</li>\s*(?=<li\s+class="b_algo"|</ol>)', raw)
    if not blocks:
        # 备用：直接在整个页面找 b_algo 块
        blocks = re.findall(r'(?is)<li\s+class="b_algo"[^>]*>(.*?)</li>', raw)

    for block in blocks:
        if len(results) >= max_results:
            break
        # 提取 <a> 标签中的 href 和文本
        link_match = re.search(
            r'<a[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', block, re.DOTALL)
        if not link_match:
            continue
        url_link = link_match.group(1)
        # 去掉所有 HTML 标签得到纯文本标题
        title_raw = re.sub(r'<[^>]+>', '', link_match.group(2))
        title = _html.unescape(title_raw).strip()
        if not title or not url_link.startswith("http"):
            continue
        # 跳过 Bing 自身的链接
        if "bing.com" in url_link or "microsoft.com" in url_link:
            continue
        # 摘要
        snippet = ""
        snippet_match = re.search(r'(?is)<p[^>]*>(.*?)</p>', block)
        if snippet_match:
            snippet = _html.unescape(re.sub(r'<[^>]+>', '', snippet_match.group(1))).strip()
        snippet = re.sub(r'\s+', ' ', snippet).strip()
        results.append({
            "title": title,
            "url": url_link,
            "snippet": snippet,
            "source": "bing",
        })

    # 方案二（回退）：如果 b_algo 没命中，用 id="b_results" 里的 <a> 标签
    if not results:
        body = raw
        # 找到结果区域
        results_start = body.find('id="b_results"')
        if results_start < 0:
            results_start = 0
        body = body[results_start:]
        # 找所有含 href 的 <a> 标签
        links = re.findall(
            r'<a[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', body, re.DOTALL)
        for url_link, title_raw in links:
            if len(results) >= max_results:
                break
            title = _html.unescape(re.sub(r'<[^>]+>', '', title_raw)).strip()
            if not title or not url_link.startswith("http"):
                continue
            if "bing.com" in url_link or "microsoft.com" in url_link:
                continue
            if len(title) < 5:  # 太短的标题不可用
                continue
            results.append({
                "title": title,
                "url": url_link,
                "snippet": "",
                "source": "bing",
            })

    return results


def _ddgs_search(query: str, max_results: int = 5) -> list[dict]:
    """DuckDuckGo（需 ddgs 库，网络通时可用；超时 6 秒后迅速回退）。"""
    try:
        from ddgs import DDGS                                # noqa: PLC0415
    except ImportError:
        return []
    try:
        raw = list(DDGS(timeout=2).text(query, max_results=max_results, backend="auto"))
    except Exception:
        return []
    results = []
    for item in raw:
        results.append({
            "title": item.get("title", ""),
            "url": item.get("href", ""),
            "snippet": item.get("body", ""),
            "source": "ddgs",
        })
    return results


def search_web(query: str, max_results: int = 5) -> list[dict]:
    """通用网页搜索，自动选择可用后端。

    返回列表每项：{"title", "url", "snippet", "source"}
    """
    if not query or not query.strip():
        return []

    # 主通道：Bing（国内可直达，可靠）
    results = _bing_html(query, max_results)
    if results:
        return results

    # 备用：ddgs（需网络通 DuckDuckGo）
    return _ddgs_search(query, max_results)


def fetch_page(url: str, timeout: int = 10) -> tuple[str | None, str]:
    """抓取单个网页，返回 (纯文本, 页面标题)。

    纯文本去标签后最多 6000 字符；失败返回 (None, "")。
    """
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept-Language": "zh-CN,zh;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception:
        return None, ""
    # 提取 <title>
    title_match = re.search(r'(?is)<title[^>]*>(.*?)</title>', raw)
    page_title = _html.unescape(re.sub(r'\s+', ' ', title_match.group(1) if title_match else "")).strip()
    # 去掉 script / style / nav / footer / header，再去标签
    text = re.sub(r'(?is)<(script|style|nav|footer|header).*?</\1>', ' ', raw)
    text = re.sub(r'(?s)<[^>]+>', ' ', text)
    text = _html.unescape(re.sub(r'\s+', ' ', text)).strip()
    return text[:6000], page_title