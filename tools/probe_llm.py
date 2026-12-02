# -*- coding: utf-8 -*-
"""
probe_llm.py · 模型端点自检（不打印密钥）

用途：
  在把 key 填进各个 Agent 的 .env 之前，先确认"这个端点 + 这个模型"到底通不通。
  只发一次最小请求（max_tokens=16），失败时说清楚是密钥问题、网络问题还是模型名问题。

支持的端点：
  阿里云百炼   https://dashscope.aliyuncs.com/compatible-mode/v1   （需 API-KEY）
  本机 Ollama  http://127.0.0.1:11434/v1                          （key 随便填，如 ollama）
  vLLM / LM Studio 等任何 OpenAI 兼容端点

用法：
  python tools/probe_llm.py
  python tools/probe_llm.py --base-url http://127.0.0.1:11434/v1 --api-key ollama --model qwen2.5:7b
  python tools/probe_llm.py --list-models

不读也不打印任何密钥内容，只显示打码后的形式。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_CANDIDATES = [
    ROOT / ".env",
    ROOT / "config" / ".env",
    ROOT / "agent_demo_submit" / "v1" / "code" / ".env",
]
KEY_NAMES = ("AGENT_API_KEY", "DASHSCOPE_API_KEY", "OPENAI_API_KEY")
BASE_NAMES = ("AGENT_BASE_URL", "OPENAI_BASE_URL")
MODEL_NAMES = ("AGENT_MODEL", "OPENAI_MODEL")


def _read_env() -> dict:
    values = {}
    for path in ENV_CANDIDATES:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, _, value = line.partition("=")
            values.setdefault(name.strip(), value.strip().strip('"').strip("'"))
    return values


def resolve(args):
    env_file = _read_env()
    paths = [path for path in ENV_CANDIDATES if path.is_file()]

    def pick(names, default=""):
        for name in names:
            value = os.environ.get(name) or env_file.get(name)
            if value and value.strip():
                return value.strip()
        return default

    base_url = args.base_url or pick(BASE_NAMES,
                                     "https://dashscope.aliyuncs.com/compatible-mode/v1")
    api_key = args.api_key or pick(KEY_NAMES, "")
    model = args.model or pick(MODEL_NAMES, "qwen-plus")
    return base_url, api_key, model, paths


def mask(key: str) -> str:
    if not key:
        return "(未配置)"
    if len(key) <= 8:
        return "*" * len(key)
    return key[:4] + "*" * 8 + key[-4:]


def call(url, key, payload=None, timeout=30, method="POST"):
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, method=method,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, response.read().decode("utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser(description="模型端点自检（不打印密钥）")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--list-models", action="store_true", help="只拉 /models 列表")
    args = parser.parse_args()

    base_url, api_key, model, env_file = resolve(args)
    base_url = base_url.rstrip("/")

    print("端点     : {0}".format(base_url))
    print("模型     : {0}".format(model))
    print("密钥     : {0}".format(mask(api_key)))
    if env_file:
        print("配置来源 : 环境变量 + {0}".format(
            "、".join(str(path) for path in env_file)))

    if not api_key:
        print("\n未找到密钥。三条合法路径：")
        print("  1) 百炼控制台建 API-KEY，写进 .env：AGENT_API_KEY=sk-xxxx（新用户有免费额度）")
        print("  2) 本机 Ollama：ollama pull qwen2.5:7b，然后")
        print("     AGENT_BASE_URL=http://127.0.0.1:11434/v1  AGENT_API_KEY=ollama  AGENT_MODEL=qwen2.5:7b")
        print("  3) 继续用规则模式（不需要任何密钥）")
        print("\n注意：GitHub 上公开分享的 key 属于泄露凭据，不要使用。")
        return 2

    if args.list_models:
        try:
            status, body = call(base_url + "/models", api_key, None, args.timeout, "GET")
        except urllib.error.HTTPError as exc:
            print("\n/models 返回 HTTP {0}：{1}".format(
                exc.code, exc.read().decode("utf-8", errors="replace")[:300]))
            return 1
        except Exception as exc:                              # noqa: BLE001
            print("\n/models 连接失败：{0}: {1}".format(type(exc).__name__, exc))
            print("如果是 Ollama，请先确认 ollama serve 已在运行。")
            return 1
        print("\nHTTP {0}".format(status))
        try:
            data = json.loads(body)
            names = [item.get("id") for item in data.get("data", [])]
            print("可用模型：{0}".format("、".join(names[:20]) or "(空)"))
        except ValueError:
            print(body[:500])
        return 0

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "只回复 pong 两个字符"}],
        "max_tokens": 16,
        "temperature": 0,
    }
    started = time.time()
    try:
        status, body = call(base_url + "/chat/completions", api_key, payload, args.timeout)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        print("\n调用失败 HTTP {0}：{1}".format(exc.code, detail))
        if exc.code in (401, 403):
            print("→ 密钥无效或权限不足；确认 key 与控制台账号一致。")
        elif exc.code == 404:
            print("→ 端点或模型名不对；Ollama 的地址是 /v1，模型名要写 ollama list 里的完整名字。")
        return 1
    except urllib.error.URLError as exc:
        print("\n连接失败：{0}".format(exc.reason))
        print("→ 端点不可达：检查网络/代理；Ollama 需先运行 ollama serve。")
        return 1
    except Exception as exc:                                  # noqa: BLE001
        print("\n调用异常：{0}: {1}".format(type(exc).__name__, exc))
        return 1

    elapsed = time.time() - started
    print("\nHTTP {0} ｜ 耗时 {1:.2f}s".format(status, elapsed))
    try:
        data = json.loads(body)
        content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "")
        usage = data.get("usage") or {}
        print("回复     : {0}".format((content or "(空)").strip()[:120]))
        print("用量     : {0}".format(usage or "(未返回)"))
    except ValueError:
        print(body[:500])

    print("\n[OK] 端点可用。把同样的 AGENT_BASE_URL / AGENT_API_KEY / AGENT_MODEL 写进各 Agent 的 .env 即可。")
    return 0


if __name__ == "__main__":
    sys.exit(main())