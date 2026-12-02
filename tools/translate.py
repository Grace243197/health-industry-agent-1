# -*- coding: utf-8 -*-
"""
translate.py · 英文原文 → 中文（机翻，带缓存）

为什么用它：
  课件的验收要求是「中文能讲清楚」，但知识库与 PubMed 的素材几乎都是英文。
  这里复用 MyMemory 的免费翻译接口作为组件（无需 key），失败时再试 Google
  的公共端点；两者都不通就返回空字符串，界面回退到英文原文并明确标注。

边界：
  - 只翻译展示用文本，不改写原文、不翻译用户问题；
  - 结果写进 output/translation_cache.json，同一句不重复请求；
  - 机翻只用于理解，引用仍以英文原文为准。
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import threading
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "output"
CACHE_PATH = OUTPUT / "translation_cache.json"

_LOCK = threading.Lock()
_CACHE: dict | None = None
_CJK = re.compile(r"[\u4e00-\u9fff]")


def _load_cache() -> dict:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    _CACHE = {}
    if CACHE_PATH.is_file():
        try:
            data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _CACHE = data
        except (json.JSONDecodeError, OSError):
            _CACHE = {}
    return _CACHE


def _save_cache() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    try:
        CACHE_PATH.write_text(json.dumps(_CACHE or {}, ensure_ascii=False),
                              encoding="utf-8")
    except OSError:
        pass


def _is_chinese(text: str) -> bool:
    compact = re.sub(r"\s+", "", text or "")
    if not compact:
        return True
    return len(_CJK.findall(compact)) / len(compact) > 0.3


def _mymemory(text: str, timeout: int) -> str:
    url = ("https://api.mymemory.translated.net/get?q=" + urllib.parse.quote(text)
           + "&langpair=en|zh-CN")
    request = urllib.request.Request(url, headers={"User-Agent": "sleep-research-agent/3.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8", errors="replace"))
    translated = (data.get("responseData") or {}).get("translatedText") or ""
    translated = html.unescape(translated).strip()
    if not translated or "MYMEMORY WARNING" in translated.upper():
        return ""
    if translated.lower() == text.lower():
        return ""
    return translated


def _google(text: str, timeout: int) -> str:
    url = ("https://translate.googleapis.com/translate_a/single?client=gtx"
           "&sl=en&tl=zh-CN&dt=t&q=" + urllib.parse.quote(text))
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8", errors="replace"))
    translated = "".join(part[0] for part in (data[0] or []) if part and part[0]).strip()
    return translated if translated and translated.lower() != text.lower() else ""


def to_zh(text: str, timeout: int = 8) -> str:
    """返回中文译文；无法翻译时返回空字符串（调用方应回退英文）。"""
    source = re.sub(r"\s+", " ", text or "").strip()
    if not source or _is_chinese(source):
        return source

    key = hashlib.sha1(source.encode("utf-8")).hexdigest()
    with _LOCK:
        cache = _load_cache()
        if key in cache:
            return cache[key]

    translated = ""
    for translate in (_mymemory, _google):
        try:
            translated = translate(source, timeout)
        except Exception:                                   # noqa: BLE001
            translated = ""
        if translated:
            break

    with _LOCK:
        if translated:
            _load_cache()[key] = translated
            _save_cache()
    return translated


def to_zh_many(texts, timeout: int = 8) -> list[str]:
    return [to_zh(text, timeout) for text in (texts or [])]