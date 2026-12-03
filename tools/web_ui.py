# -*- coding: utf-8 -*-
"""
web_ui.py · 本地网页：中文提问 → 带出处与证据等级的答案 → PDF

设计说明（unslop 九轮）：
  - 方向：成人睡眠监测行业调研，性格「冷静、精确、像夜班实验记录」；
    中性色走 ink 冷灰，强调色只用一个青绿，用在主操作、选中与证据等级点上。
  - 一个亮点：首页右侧的「最近一次回答」深色预览，内容是真实历史，不是假数据。
  - 签名细节：证据等级点（A 青绿 / B 琥珀 / C 灰），全站统一。

安全边界：
  - 只监听 127.0.0.1；
  - /download/ 只放行 output/ 下 <时间戳>_report.pdf|md；
  - /kb 的写操作全部走 knowledge-agent/run_cli.py，网页不直接改文件。
"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import os
import re
import subprocess
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ask_report import (HISTORY, OUTPUT, ROOT, answer_question, clip_text,
                        default_model, model_configured)
from zh_terms import to_english_query

# industry_report 导入较重（含 urllib + registry 解析），延迟到使用时再加载
_generate_industry_report = None


def _get_industry_report():
    global _generate_industry_report
    if _generate_industry_report is None:
        from industry_report import generate as _generate_industry_report  # noqa: PLC0415
    return _generate_industry_report

FILE_PATTERN = re.compile(r"^\d{8}-\d{6}_report\.(pdf|md)$")
STAMP_PATTERN = re.compile(r"^(\d{8}-\d{6})_report\.md$")
KNOWLEDGE_CLI = ROOT / "knowledge-agent" / "run_cli.py"
KB_REGISTRY = ROOT / "knowledge-agent" / "knowledge_base" / "registry.jsonl"
KB_TOPICS = ROOT / "knowledge-agent" / "knowledge_base" / "topics"
MODEL_OPTIONS = [
    ("qwen3.6-flash", "qwen3.6-flash · 快"),
    ("qwen3.7-plus", "qwen3.7-plus · 强"),
    ("qwen3.8-max", "qwen3.8-max · 最强"),
    ("glm-5", "glm-5"),
    ("kimi-k2.5", "kimi-k2.5"),
    ("deepseek-v4-pro", "deepseek-v4-pro"),
]

ICONS = {
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "download": '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 21h16"/>',
    "file": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
            '<path d="M14 3v5h5"/>',
    "shield": '<path d="M12 3 5 6v5c0 4 3 7 7 9 4-2 7-5 7-9V6z"/>'
              '<path d="m9 12 2 2 4-4"/>',
    "back": '<path d="M19 12H5"/><path d="m12 19-7-7 7-7"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "db": '<ellipse cx="12" cy="5" rx="7" ry="3"/>'
          '<path d="M5 5v6c0 1.7 3.1 3 7 3s7-1.3 7-3V5"/>'
          '<path d="M5 11v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"/>',
}


def icon(name: str, size: int = 16) -> str:
    return ('<svg class="icon" width="{0}" height="{0}" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="1.5" stroke-linecap="round" '
            'stroke-linejoin="round" aria-hidden="true">{1}</svg>').format(size, ICONS[name])


STYLE = """
:root {
  color-scheme: light;
  --bg: #f5f7fa;
  --card: #ffffff;
  --raised: #eceff4;
  --ink: #111827;
  --ink-2: #4b5565;
  --muted: #6b7487;
  --line: rgba(17, 24, 39, .10);
  --accent: #0f766e;
  --accent-soft: #e6f4f1;
  --good: #15803d;
  --warn: #b45309;
  --bad: #b91c1c;
  --ease: cubic-bezier(.22, 1, .36, 1);
  --mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Consolas, monospace;
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0; background: var(--bg); color: var(--ink);
  font: 400 15px/1.65 "Noto Sans SC", "Source Han Sans SC", "PingFang SC",
        "Microsoft YaHei", system-ui, sans-serif;
  font-feature-settings: "tnum" 1;
  -webkit-font-smoothing: antialiased;
}
a { color: inherit; }
.icon { flex: none; vertical-align: -3px; }
.shell { max-width: 1120px; margin: 0 auto; padding: 0 24px; }
.topbar {
  height: 64px; display: flex; align-items: center; justify-content: space-between;
  gap: 24px; border-bottom: 1px solid var(--line);
}
.brand {
  display: inline-flex; align-items: center; gap: 10px;
  font-size: 16px; font-weight: 500; text-decoration: none; letter-spacing: 0;
}
.brand-mark {
  width: 24px; height: 24px; border-radius: 7px; background: var(--ink); color: #fff;
  display: grid; place-items: center; font-size: 12px; line-height: 1;
}
.nav { display: flex; align-items: center; gap: 22px; font-size: 14px; color: var(--ink-2); }
.nav a { text-decoration: none; }
.nav a:hover { color: var(--ink); }
.local {
  display: inline-flex; align-items: center; gap: 7px;
  font: 12px var(--mono); color: var(--muted);
}
.dot { width: 6px; height: 6px; border-radius: 50%; background: var(--good); flex: none; }
.hero {
  display: grid; grid-template-columns: minmax(0, 1.12fr) minmax(0, .88fr);
  gap: 40px; align-items: center; padding: 56px 0 32px;
  animation: rise .45s var(--ease) both;
}
.eyebrow { margin: 0; font: 12px var(--mono); color: var(--muted); letter-spacing: .02em; }
h1 { margin: 12px 0 12px; font-size: 40px; line-height: 1.18; font-weight: 500; letter-spacing: -.01em; }
.lede { margin: 0; max-width: 34em; font-size: 16px; color: var(--ink-2); }
.preview {
  background: #0e1418; color: #eef0f5; border-radius: 18px; padding: 20px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, .06);
}
.preview-head {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  font: 12px var(--mono); color: #7a8296; margin-bottom: 16px;
}
.preview-q { margin: 0 0 10px; font-size: 13px; color: #a3a9b8; }
.preview-a { margin: 0; font-size: 15px; line-height: 1.65; color: #eef0f5; }
.preview-src { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; }
.chip {
  font: 12px var(--mono); color: #a3a9b8;
  border: 1px solid rgba(238, 240, 245, .14); border-radius: 6px; padding: 3px 8px;
}
.grid {
  display: grid; grid-template-columns: minmax(0, 1fr) 320px;
  gap: 24px; align-items: start; padding-bottom: 64px;
}
.card {
  background: var(--card); border: 1px solid var(--line);
  border-radius: 16px; padding: 24px;
}
.card + .card { margin-top: 16px; }
.card-title { margin: 0; font-size: 15px; font-weight: 500; }
.card-hint { margin: 4px 0 0; font-size: 13px; color: var(--muted); }
form { margin: 0; }
textarea, input[type=text] {
  width: 100%; border: 1px solid var(--line); border-radius: 12px;
  background: var(--raised); color: var(--ink); font: inherit;
}
textarea { min-height: 92px; padding: 14px 16px; resize: vertical; }
input[type=text] { height: 40px; padding: 0 12px; font-size: 14px; }
textarea:focus, input[type=text]:focus {
  outline: 2px solid var(--accent); outline-offset: 1px; background: #fff;
}
.form-row {
  display: flex; align-items: center; justify-content: space-between;
  gap: 16px; flex-wrap: wrap; margin-top: 12px;
}
.check { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; color: var(--ink-2); white-space: nowrap; }
.check input { accent-color: var(--accent); }
select {
  height: 40px; padding: 0 10px; border: 1px solid var(--line); border-radius: 10px;
  background: var(--raised); color: var(--ink); font: inherit; font-size: 13px;
}
.mode-group { display: inline-flex; gap: 4px; padding: 3px; border: 1px solid var(--line); border-radius: 10px; background: var(--raised); }
.mode-group label { display: inline-flex; align-items: center; gap: 6px; padding: 6px 10px; border-radius: 7px; font-size: 13px; cursor: pointer; }
.mode-group label:has(input:checked) { background: var(--card); box-shadow: 0 1px 2px rgba(0,0,0,.05); }
.mode-group input { accent-color: var(--accent); }
.approve { width: 120px; height: 34px; padding: 0 10px; font-size: 13px; }
.primary {
  display: inline-flex; align-items: center; gap: 8px; height: 44px; padding: 0 20px;
  border: 0; border-radius: 10px; background: var(--ink); color: #fff;
  font: 500 15px/1 inherit; cursor: pointer;
  transition: background-color .14s var(--ease);
}
.primary:hover { background: #000; }
.primary:active { transform: translateY(1px); }
.hint { margin: 10px 0 0; font-size: 12px; color: var(--muted); }
.stat { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; padding: 9px 0; border-bottom: 1px solid var(--line); }
.stat:last-child { border-bottom: 0; }
.stat span { font-size: 14px; color: var(--ink-2); }
.stat b { font: 500 16px var(--mono); }
.level { display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: 6px; vertical-align: 1px; }
.level.A { background: var(--accent); }
.level.B { background: var(--warn); }
.level.C { background: var(--muted); }
.search { position: relative; margin-top: 14px; }
.search .icon { position: absolute; left: 12px; top: 50%; transform: translateY(-50%); color: var(--muted); }
.search input { padding-left: 36px; }
.list { list-style: none; margin: 10px 0 0; padding: 0; }
.hist {
  display: grid; grid-template-columns: 96px minmax(0, 1fr) auto;
  gap: 12px; align-items: center; min-height: 44px; padding: 8px 0;
  border-bottom: 1px solid var(--line);
}
.hist:last-child { border-bottom: 0; }
.hist time { font: 12px var(--mono); color: var(--muted); }
.hist .q {
  font-size: 14px; color: var(--ink); text-decoration: none;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.hist .q:hover { text-decoration: underline; }
.hist .meta { display: inline-flex; align-items: center; gap: 10px; font: 12px var(--mono); color: var(--muted); }
.hist .meta a { color: var(--ink-2); text-decoration: none; }
.hist .meta a:hover { color: var(--ink); }
.empty { margin: 12px 0 0; font-size: 13px; color: var(--muted); }
.result-head { padding: 40px 0 8px; }
.result-head h1 { font-size: 32px; margin: 8px 0; }
.crumb { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--muted); text-decoration: none; }
.crumb:hover { color: var(--ink); }
.meta { display: flex; flex-wrap: wrap; gap: 14px; font: 12px var(--mono); color: var(--muted); }
.answer { white-space: pre-wrap; font-size: 15px; line-height: 1.78; color: var(--ink); }
.note {
  margin: 14px 0 0; padding: 12px 14px; border-radius: 10px;
  background: var(--accent-soft); color: #115e59; font-size: 13px;
}
.table-wrap { overflow-x: auto; margin-top: 12px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th {
  padding: 0 12px 8px 0; text-align: left; font: 500 12px var(--mono);
  color: var(--muted); white-space: nowrap; border-bottom: 1px solid var(--line);
}
td { padding: 10px 12px 10px 0; border-bottom: 1px solid var(--line); vertical-align: top; color: var(--ink-2); }
th:last-child, td:last-child { padding-right: 0; }
td.src { font: 12px var(--mono); color: var(--ink); white-space: nowrap; }
td .sub { display: block; margin-top: 2px; font-size: 12px; color: var(--muted); }
details.orig { margin-top: 6px; font-size: 12px; color: var(--muted); }
details.orig summary { cursor: pointer; color: var(--ink-2); font-family: var(--mono); }
details.orig p { margin: 6px 0 0; line-height: 1.6; white-space: pre-wrap; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 18px; }
.btn {
  display: inline-flex; align-items: center; gap: 6px; height: 38px; padding: 0 14px;
  border: 1px solid var(--line); border-radius: 9px; background: var(--raised);
  color: var(--ink); text-decoration: none; font-size: 14px; white-space: nowrap;
  transition: background-color .14s var(--ease), border-color .14s var(--ease);
}
.btn:hover { background: #e3e8ee; }
.btn.solid { background: var(--ink); border-color: var(--ink); color: #fff; }
.btn.solid:hover { background: #000; }
.btn.small { height: 30px; padding: 0 10px; font-size: 12px; }
.notice { margin: 0 0 16px; padding: 12px 14px; border-radius: 10px; font-size: 13px; }
.notice.ok { background: var(--accent-soft); color: #115e59; }
.notice.bad { background: #fef2f2; color: var(--bad); }
.topic-body h1 { font-size: 24px; margin: 0 0 16px; }
.topic-body h2 { font-size: 17px; margin: 24px 0 10px; font-weight: 500; }
.topic-body h3 { font-size: 15px; margin: 18px 0 8px; font-weight: 500; }
.topic-body p { margin: 8px 0; color: var(--ink-2); line-height: 1.75; }
.topic-body ul { margin: 8px 0; padding-left: 22px; color: var(--ink-2); }
.topic-body li { margin: 4px 0; line-height: 1.7; }
.topic-body code { font-family: var(--mono); font-size: 12px; background: var(--raised); padding: 1px 4px; border-radius: 4px; }
#progress { margin-top: 14px; }
#progress[hidden] { display: none; }
.progress-card {
  width: auto; background: var(--raised);
  border-radius: 12px; padding: 14px; border: 1px solid var(--line);
}
.mode-guide {
  display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px; margin-top: 12px;
}
.mode-guide div { padding: 10px 12px; border: 1px solid var(--line); border-radius: 10px; background: var(--card); }
.mode-guide b { display: block; font-size: 13px; font-weight: 500; }
.mode-guide span { display: block; margin-top: 3px; font-size: 12px; color: var(--muted); line-height: 1.55; }
@media (max-width: 880px) { .mode-guide { grid-template-columns: 1fr; } }
.progress-card strong { font-size: 16px; font-weight: 500; }
.progress-card p { margin: 8px 0 0; font-size: 13px; color: var(--muted); }
.progress-bar { height: 4px; margin-top: 16px; border-radius: 999px; background: var(--raised); overflow: hidden; }
.progress-bar span { display: block; height: 100%; width: 0%; background: var(--accent); transition: width 0.5s ease; }
.progress-steps { margin: 12px 0 0; padding: 0; list-style: none; font-size: 12px; color: var(--muted); }
.progress-steps li { padding: 3px 0; }
.progress-steps li.on { color: var(--ink); }
.inline-form { display: inline-flex; align-items: center; gap: 6px; margin: 0; }
.tiny-input { width: 96px; height: 30px; padding: 0 8px; font-size: 12px; }
footer {
  display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  border-top: 1px solid var(--line); padding: 20px 0 40px;
  font-size: 12px; color: var(--muted);
}
@keyframes rise { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
@media (max-width: 880px) {
  .hero { grid-template-columns: 1fr; gap: 24px; padding-top: 32px; }
  .grid { grid-template-columns: 1fr; }
  h1 { font-size: 32px; }
  .preview { order: 2; }
  .hist { grid-template-columns: minmax(0, 1fr) auto; }
  .hist time { grid-column: 1 / -1; }
}
@media (prefers-reduced-motion: reduce) {
  * { animation: none !important; transition: none !important; }
}
"""


MODE_GUIDE_HTML = """
<div class="mode-guide">
  <div><b>行业报告（推荐）</b><span>四方向 + 4 个代表岗位 + 跨方向综合；课程/答辩报告首选。约 30–90 秒。</span></div>
  <div><b>Agent 调研</b><span>单问题走五 Agent：采集→入库→冻结→生成→校验；需要新来源时用。约 20–60 秒。</span></div>
  <div><b>快速问答</b><span>只查现有 41 份来源，模型组织答案；最快，不新增来源。约 5–15 秒。</span></div>
</div>
"""


PROGRESS_HTML = """
<div id="progress" hidden>
  <div class="progress-card" role="status" aria-live="polite">
    <strong>正在生成报告</strong>
    <p id="progress-step">准备中</p>
    <div class="progress-bar"><span id="progress-fill"></span></div>
    <ul class="progress-steps" id="progress-steps"></ul>
    <p>复杂问题可能需要 30–120 秒，请不要关闭页面。完成后自动跳转结果页。</p>
  </div>
</div>
<script>
(function () {
  var form = document.querySelector('form[action="/ask"]');
  if (!form) return;
  var box = document.getElementById('progress');
  var stepEl = document.getElementById('progress-step');
  var listEl = document.getElementById('progress-steps');
  var fillEl = document.getElementById('progress-fill');
  form.addEventListener('submit', function (event) {
    event.preventDefault();
    var checked = form.querySelector('input[name="mode"]:checked');
    var mode = checked ? checked.value : 'industry';
    var steps = mode === 'industry'
      ? ['联网搜索行业资料', '读取主题页与招聘卡', '抓取公开机构页面', '模型撰写四方向报告', '导出 PDF']
      : (mode === 'agent'
        ? ['采集来源（PubMed/EuropePMC）', '入库 / 冻结', 'Bing 联网搜索补充', '规则校验', '模型组织答案', '导出 PDF']
        : ['检索知识库', '模型组织答案', '导出 PDF']);
    box.hidden = false;
    listEl.innerHTML = steps.map(function (text) {
      return '<li>' + text + '</li>';
    }).join('');
    var current = 0;
    stepEl.textContent = steps[0];
    listEl.children[0].className = 'on';
    // 真实进度：每 8 秒推进一步，最多到倒数第二步（最后一步等真正完成）
    var timer = setInterval(function () {
      if (current < steps.length - 2) {
        current++;
        stepEl.textContent = steps[current];
        Array.prototype.forEach.call(listEl.children, function (item, i) {
          item.className = i <= current ? 'on' : '';
        });
      }
      fillEl.style.width = Math.min(95, Math.round((current + 1) / steps.length * 100)) + '%';
    }, 8000);
    fetch('/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8' },
      body: new URLSearchParams(new FormData(form))
    })
      .then(function (response) {
        clearInterval(timer);
        if (!response.ok) {
          stepEl.textContent = '生成失败：HTTP ' + response.status;
          fillEl.style.background = 'var(--bad)';
          return;
        }
        // 服务端返回的是含 JS 跳转的 HTML，直接写入页面即可跳转
        response.text().then(function(html) {
          document.open();
          document.write(html);
          document.close();
        });
      })
      .catch(function (error) {
        clearInterval(timer);
        stepEl.textContent = '生成失败：' + (error.message || '请返回重试');
        fillEl.style.background = 'var(--bad)';
      });
  });
})();
</script>
"""


def page(title: str, body: str) -> bytes:
    document = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>{style}</style></head>
<body>
<header class="shell topbar">
  <a class="brand" href="/"><span class="brand-mark">眠</span>睡眠监测调研</a>
  <nav class="nav">
    <a href="/">提问</a>
    <a href="/kb">审批台</a>
    <a href="/#history">历史</a>
    <span class="local"><span class="dot"></span>本地运行</span>
  </nav>
</header>
<main class="shell">{body}</main>
<footer class="shell">
  <span>成人睡眠监测 · 多 Agent 调研体系</span>
  <span>仅监听 127.0.0.1，不对外网开放</span>
  <span>设计方法参考 <a href="https://github.com/heydamir/unslop">unslop</a>（CC BY 4.0）</span>
</footer>
</body></html>""".format(title=html.escape(title), style=STYLE, body=body)
    return document.encode("utf-8")


def _stamp_to_text(stamp: str) -> str:
    if not stamp:
        return ""
    try:
        moment = datetime.datetime.fromisoformat(stamp)
        return moment.strftime("%m-%d %H:%M")
    except ValueError:
        pass
    try:
        moment = datetime.datetime.strptime(stamp, "%Y%m%d-%H%M%S")
    except (TypeError, ValueError):
        return stamp
    return moment.strftime("%m-%d %H:%M")


def _md_to_html(text: str) -> str:
    """把简单 Markdown 转成 HTML（标题/加粗/列表/链接/段落）。"""
    import re as _re
    lines = text.split("\n")
    out, in_list = [], False
    for line in lines:
        stripped = line.rstrip()
        # 空行结束列表
        if not stripped:
            if in_list:
                out.append("</ul>")
                in_list = False
            out.append("")
            continue
        # 标题
        m = _re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if m:
            if in_list:
                out.append("</ul>")
                in_list = False
            level = len(m.group(1))
            out.append("<h{0}>{1}</h{0}>".format(level, _re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", m.group(2))))
            continue
        # 无序列表
        m = _re.match(r"^[-*]\s+(.+)$", stripped)
        if m:
            if not in_list:
                out.append("<ul>")
                in_list = True
            item = _re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", m.group(1))
            out.append("<li>{0}</li>".format(item))
            continue
        # 普通段落
        if in_list:
            out.append("</ul>")
            in_list = False
        line_html = _re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", stripped)
        out.append("<p>{0}</p>".format(line_html))
    if in_list:
        out.append("</ul>")
    return "\n".join(out)
    if not stamp:
        return ""
    try:
        moment = datetime.datetime.fromisoformat(stamp)
        return moment.strftime("%m-%d %H:%M")
    except ValueError:
        pass
    try:
        moment = datetime.datetime.strptime(stamp, "%Y%m%d-%H%M%S")
    except (TypeError, ValueError):
        return stamp
    return moment.strftime("%m-%d %H:%M")


def _clip_words(text: str, limit: int) -> str:
    return clip_text(text, limit)


# --- 内存缓存：避免每次请求都遍历 output/ 下所有文件 ---
_history_cache: list | None = None
_history_mtime: float = 0.0
_output_mtimes: dict[str, float] = {}


def _cache_stale() -> bool:
    """检查缓存是否过期（history.jsonl 或任何 report.md 有变更）。"""
    try:
        if HISTORY.is_file():
            current = HISTORY.stat().st_mtime
        else:
            current = 0
    except OSError:
        return True
    if abs(current - _history_mtime) > 0.1:
        return True
    if OUTPUT.is_dir():
        try:
            for md_path in OUTPUT.glob("*_report.md"):
                key = md_path.name
                try:
                    mtime = md_path.stat().st_mtime
                except OSError:
                    return True
                if _output_mtimes.get(key, 0) != mtime:
                    return True
        except Exception:                                   # noqa: BLE001
            return True
    return False


def _update_cache_timestamps() -> None:
    global _history_mtime, _output_mtimes
    try:
        _history_mtime = HISTORY.stat().st_mtime if HISTORY.is_file() else 0
    except OSError:
        _history_mtime = 0
    _output_mtimes = {}
    if OUTPUT.is_dir():
        try:
            for md_path in OUTPUT.glob("*_report.md"):
                try:
                    _output_mtimes[md_path.name] = md_path.stat().st_mtime
                except OSError:
                    pass
        except Exception:                                   # noqa: BLE001
            pass


def load_history(force: bool = False) -> list:
    """读 output/history.jsonl；旧报告没有记录时从 Markdown 标题反推问题。

    内存缓存：仅在 history.jsonl 或任意 report.md 时间戳变化时才重新读取。
    """
    global _history_cache
    if not force and _history_cache is not None and not _cache_stale():
        return _history_cache

    records, seen = [], set()
    if HISTORY.is_file():
        for line in HISTORY.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not record.get("question"):
                continue
            match = STAMP_PATTERN.match(record.get("report_md") or "")
            record["stamp"] = match.group(1) if match else ""
            if record["stamp"]:
                snapshot = OUTPUT / "{0}_result.json".format(record["stamp"])
                if snapshot.is_file() and not record.get("snapshot"):
                    record["snapshot"] = snapshot.name
            records.append(record)
            if record.get("report_md"):
                seen.add(record["report_md"])

    if OUTPUT.is_dir():
        for md_path in sorted(OUTPUT.glob("*_report.md")):
            if md_path.name in seen:
                continue
            match = STAMP_PATTERN.match(md_path.name)
            text = md_path.read_text(encoding="utf-8", errors="replace")
            heading = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
            pdf_path = md_path.with_suffix(".pdf")
            stamp = match.group(1) if match else ""
            snapshot = OUTPUT / "{0}_result.json".format(stamp) if stamp else None
            if "生成方式：**规则模板" in text:
                mode = "pipeline"
            elif "模型组织" in text:
                mode = "llm"
            else:
                mode = "local"
            records.append({
                "time": (datetime.datetime.strptime(stamp, "%Y%m%d-%H%M%S").isoformat()
                         if stamp else ""),
                "question": heading.group(1).strip() if heading else md_path.stem,
                "mode": mode,
                "used_llm": mode == "llm",
                "hits": 0,
                "stamp": stamp,
                "snapshot": snapshot.name if snapshot and snapshot.is_file() else "",
                "report_md": md_path.name,
                "report_pdf": pdf_path.name if pdf_path.is_file() else "",
                "legacy": True,
            })

    records.sort(key=lambda item: (item.get("time", ""), item.get("report_md", "")),
                 reverse=True)

    _history_cache = records
    _update_cache_timestamps()
    return records


def load_report(stamp: str) -> dict | None:
    """历史点进去仍渲染结果页：优先读 JSON 快照，旧报告从 Markdown 反推。"""
    if not re.fullmatch(r"\d{8}-\d{6}", stamp or ""):
        return None
    snapshot = OUTPUT / "{0}_result.json".format(stamp)
    if snapshot.is_file():
        try:
            data = json.loads(snapshot.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            data = {}
        if data.get("question") and data.get("answer"):
            data["from_history"] = True
            return data

    md_path = OUTPUT / "{0}_report.md".format(stamp)
    if not md_path.is_file():
        return None
    text = md_path.read_text(encoding="utf-8", errors="replace")
    heading = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    answer_match = re.search(r"##\s*一、[^\n]*\n+(.*?)(?=\n##\s*二、)", text, re.DOTALL)
    answer = answer_match.group(1).strip() if answer_match else ""

    evidence = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|") or "SRC" not in line:
            continue
        local = re.match(
            r"^\|\s*\d+\s*\|\s*((?:SRC|S)\d{3})（([^）]*)）\s*\|\s*([ABC])\s*\|\s*(.+?)\s*\|$", line)
        if local:
            snippet = local.group(4).strip()
            evidence.append({
                "source_id": local.group(1),
                "title": local.group(2).strip(),
                "evidence_level": local.group(3),
                "type": "report",
                "file": md_path.name,
                "text": "" if re.search(r"[\u4e00-\u9fff]", snippet) else snippet,
                "text_zh": snippet if re.search(r"[\u4e00-\u9fff]", snippet) else "",
            })
            continue
        pipeline = re.match(
            r"^\|\s*\d+\s*\|\s*((?:SRC|S)\d{3})\s*\|\s*([ABC])\s*\|\s*[^|]*\|\s*([^|]*)\|\s*([^|]*)\|",
            line)
        if pipeline:
            snippet = pipeline.group(4).strip()
            evidence.append({
                "source_id": pipeline.group(1),
                "title": pipeline.group(3).strip(),
                "evidence_level": pipeline.group(2),
                "type": "report",
                "file": md_path.name,
                "text": "" if re.search(r"[\u4e00-\u9fff]", snippet) else snippet,
                "text_zh": snippet if re.search(r"[\u4e00-\u9fff]", snippet) else "",
            })

    pdf_path = md_path.with_suffix(".pdf")
    return {
        "question": heading.group(1).strip() if heading else stamp,
        "answer": answer,
        "evidence": evidence,
        "pipeline": ("五 Agent" in text or "规则模板" in text),
        "used_llm": "模型组织" in text,
        "search_query": "",
        "md_path": md_path.name,
        "pdf_path": pdf_path.name if pdf_path.is_file() else "",
        "from_history": True,
    }


def search_history(records: list, query: str) -> list:
    needle = (query or "").strip().casefold()
    if not needle:
        return records
    return [record for record in records
            if needle in (record.get("question") or "").casefold()]


def _mode_label(record: dict) -> str:
    if record.get("mode") == "pipeline":
        return "五 Agent"
    if record.get("used_llm"):
        return "模型组织"
    return "本地汇总"


def _level(level: str) -> str:
    value = (level or "C").upper()[:1]
    if value not in ("A", "B", "C"):
        value = "C"
    return '<span class="level {0}"></span>{0}'.format(value)


def _model_select(current: str) -> str:
    options = list(MODEL_OPTIONS)
    if current and current not in [value for value, _ in options]:
        options.insert(0, (current, current + " · 当前配置"))
    body = "".join(
        '<option value="{0}"{1}>{2}</option>'.format(
            html.escape(value), " selected" if value == current else "", html.escape(label))
        for value, label in options)
    return '<select name="model" aria-label="模型">{0}</select>'.format(body)


def _history_rows(records: list, query: str = "") -> str:
    if not records:
        if query.strip():
            return '<p class="empty">没有匹配「{0}」的提问。换个关键词试试。</p>'.format(
                html.escape(query))
        return '<p class="empty">还没有历史提问。上面问一句，这里就会出现记录。</p>'
    rows = []
    for record in records[:40]:
        question = html.escape(record.get("question", ""))
        md_name = record.get("report_md") or ""
        pdf_name = record.get("report_pdf") or ""
        stamp = record.get("stamp") or ""
        if md_name and (OUTPUT / md_name).is_file():
            href = "/report/{0}".format(html.escape(stamp)) if stamp else (
                "/download/{0}".format(html.escape(md_name)))
            link = '<a class="q" href="{0}">{1}</a>'.format(href, question)
        else:
            link = '<span class="q">{0}</span>'.format(question)
        pdf = ('<a href="/download/{0}" title="下载 PDF">PDF</a>'.format(html.escape(pdf_name))
               if pdf_name and (OUTPUT / pdf_name).is_file() else "")
        hits = record.get("hits") or 0
        sources = record.get("sources") or len(record.get("source_ids") or [])
        count = "{0} 条".format(int(hits))
        if sources:
            count += " / {0} 源".format(int(sources))
        meta = '<span class="meta"><span>{0}</span><span>{1}</span>{2}</span>'.format(
            html.escape(_mode_label(record)), count, pdf)
        rows.append('<li class="hist"><time>{0}</time>{1}{2}</li>'.format(
            html.escape(_stamp_to_text(record.get("time", ""))), link, meta))
    return '<ul class="list">{0}</ul>'.format("".join(rows))


def _latest_preview() -> str:
    """首页右侧的深色预览：取最近一份报告的真实结论要点。"""
    for record in load_history():
        md_name = record.get("report_md") or ""
        path = OUTPUT / md_name
        if not md_name or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        section = re.search(r"##\s*一、[^\n]*\n+(.*?)(?=\n##\s*二、)", text, re.DOTALL)
        if not section:
            continue
        lines = [line.strip() for line in section.group(1).splitlines()
                 if line.strip() and not line.strip().startswith(">")]
        if not lines:
            continue
        excerpt = _clip_words(lines[0].lstrip("- ").strip(), 180)
        sources = record.get("source_ids") or []
        chips = "".join('<span class="chip">{0}</span>'.format(html.escape(str(sid)))
                        for sid in sources[:4])
        return """<aside class="preview">
  <div class="preview-head"><span>{0}</span><span>{1}</span></div>
  <p class="preview-q">{2}</p>
  <p class="preview-a">{3}</p>
  <div class="preview-src">{4}</div>
</aside>""".format(
            _mode_label(record), html.escape(_stamp_to_text(record.get("time", ""))),
            html.escape((record.get("question") or "")[:64]), html.escape(excerpt),
            chips or '<span class="chip">无来源编号</span>')
    return """<aside class="preview">
  <div class="preview-head"><span>最近一次回答</span><span>尚无记录</span></div>
  <p class="preview-q">还没有生成过报告</p>
  <p class="preview-a">输入一个问题，答案与出处会出现在这里。</p>
  <div class="preview-src"><span class="chip">SRC001</span><span class="chip">A 级</span></div>
</aside>"""


def _kb_stats() -> str:
    records = load_kb_records()
    counts = {"staging": 0, "frozen": 0, "archived": 0}
    for record in records:
        status = record.get("status")
        if status in counts:
            counts[status] += 1
    return """<div class="card">
  <h2 class="card-title">知识库</h2>
  <div class="stat"><span>已冻结基线</span><b>{frozen}</b></div>
  <div class="stat"><span>待审批</span><b>{staging}</b></div>
  <div class="stat"><span>已归档</span><b>{archived}</b></div>
  <p class="card-hint" style="margin-top:14px">冻结必须由人批准，Agent 不能自己批准自己。</p>
  <a class="btn small" style="margin-top:12px" href="/kb">进入审批台</a>
</div>""".format(**counts)


def home(query: str = "", error: str = "") -> bytes:
    records = load_history()
    matched = search_history(records, query)
    error_html = '<p class="notice bad">{0}</p>'.format(html.escape(error)) if error else ""
    model_text = "已配置 key" if model_configured() else "规则模式"
    current_model = default_model()
    search_value = html.escape(query or "")
    count_line = ("共 {0} 条匹配".format(len(matched)) if query.strip()
                  else "最近 {0} 条".format(min(len(matched), 40)))
    body = """
<section class="hero">
  <div>
    <p class="eyebrow">成人睡眠监测 · 行业调研</p>
    <h1>问一句，拿到带出处的答案</h1>
    <p class="lede">检索本地知识库，或走五 Agent 链路真实检索 PubMed。每条要点都带来源编号与 A/B/C 证据等级，最后导出 PDF。</p>
  </div>
  {preview}
</section>
<div class="grid">
  <div>
    <section class="card">
      {error}
      <form method="post" action="/ask">
        <label class="card-hint" for="q">问题</label>
        <textarea id="q" name="q" placeholder="例如：帮我调研一下睡眠健康行业情况" autofocus required></textarea>
        <div class="form-row">
          <div class="mode-group" role="radiogroup" aria-label="运行模式">
            <label><input type="radio" name="mode" value="industry" checked>行业报告</label>
            <label><input type="radio" name="mode" value="agent">Agent 调研</label>
            <label><input type="radio" name="mode" value="quick">快速问答</label>
          </div>
          <label class="check">模型 {model_select}</label>
        </div>
        <div class="form-row">
          <label class="check">批准人 <input class="approve" type="text" name="approve" placeholder="姓名"></label>
          <button class="primary" type="submit">生成报告</button>
        </div>
        <p class="hint">Agent 调研＝采集→知识库→生成→校验→PDF；快速问答＝本地检索＋模型组织中文答案。批准人用于冻结本轮新采来源，不填则只用已有基线。</p>
        {mode_guide}
        {progress}
      </form>
    </section>
    <section class="card" id="history">
      <h2 class="card-title">历史提问</h2>
      <p class="card-hint">{count_line}</p>
      <form class="search" method="get" action="/#history">
        {search_icon}
        <input type="text" name="q" value="{search_value}" placeholder="搜索问过的问题" aria-label="搜索历史提问">
      </form>
      {rows}
    </section>
  </div>
  <aside>
    {stats}
    <div class="card">
      <h2 class="card-title">当前模式</h2>
      <div class="stat"><span>答案生成</span><b style="font-size:13px">{model_text}</b></div>
      <div class="stat"><span>检索</span><b style="font-size:13px">本地 / PubMed</b></div>
      <p class="card-hint" style="margin-top:14px">key 是否可用以 <code>tools/probe_llm.py</code> 自检为准；401 会自动回退本地汇总。</p>
    </div>
    <div class="card">
      <h2 class="card-title">怎么用</h2>
      <p class="card-hint">1. 输入问题，选 Agent 调研或快速问答<br>2. Agent 调研会采集、冻结、生成、校验；批准人用于冻结新来源<br>3. 在结果页下载 PDF，或在历史里回看</p>
    </div>
  </aside>
</div>""".format(
        preview=_latest_preview(), error=error_html, count_line=html.escape(count_line),
        search_icon=icon("search"), search_value=search_value,
        rows=_history_rows(matched, query), stats=_kb_stats(), model_text=html.escape(model_text),
        model_select=_model_select(current_model),
        mode_guide=MODE_GUIDE_HTML, progress=PROGRESS_HTML)
    return page("睡眠监测调研 · 提问与报告", body + PROGRESS_HTML)


def result_page(result: dict) -> bytes:
    if result.get("failed"):
        body = """
<section class="result-head">
  <a class="crumb" href="/">{back} 返回提问</a>
  <h1>链路中止</h1>
</section>
<section class="card result-card">
  <div class="answer">{answer}</div>
  <div class="actions"><a class="btn" href="/">返回提问</a></div>
</section>""".format(back=icon("back"), answer=html.escape(result.get("answer", "")))
        return page("链路中止", body)

    evidence = result.get("evidence", [])
    rows = []
    for index, item in enumerate(evidence, 1):
        original = item.get("text", "")
        translated = item.get("text_zh") or ""
        text = _clip_words(translated or original, 240)
        details = ""
        if translated and original:
            details = ('<details class="orig"><summary>英文原文</summary>'
                       '<p>{0}</p></details>').format(
                           html.escape(_clip_words(original, 360)))
        title = html.escape(clip_text(item.get("title") or "", 56))
        rows.append(
            '<tr><td class="src">{0}<span class="sub">{1}</span></td>'
            '<td>{2}</td><td>{3}{4}</td></tr>'.format(
                html.escape(item.get("source_id", "")), title or "—",
                _level(item.get("evidence_level", "C")), html.escape(text), details))
    table = ('<div class="table-wrap"><table><thead><tr><th>来源</th><th>等级</th>'
             '<th>中文要点（机翻）</th></tr></thead><tbody>{0}</tbody></table></div>'.format(
                 "".join(rows)) if rows else '<p class="empty">没有命中任何原文。换一组关键词，或先入库资料。</p>')

    pdf_name = Path(result["pdf_path"]).name if result.get("pdf_path") else ""
    md_name = Path(result["md_path"]).name if result.get("md_path") else ""
    from_history = bool(result.get("from_history"))
    back_href = "/#history" if from_history else "/"
    back_label = "返回历史" if from_history else "返回提问"
    actions = []
    if pdf_name:
        actions.append('<a class="btn solid" href="/download/{0}">{1} 下载 PDF</a>'.format(
            html.escape(pdf_name), icon("download")))
    if md_name:
        actions.append('<a class="btn" href="/download/{0}">{1} 查看 Markdown</a>'.format(
            html.escape(md_name), icon("file")))
    actions.append('<a class="btn" href="{0}">{1}</a>'.format(back_href, back_label))

    if result.get("industry"):
        mode = "四方向行业报告 · {0}".format("模型组织" if result.get("used_llm") else "规则汇总")
        note = ("覆盖 R&D / Clinics / Administration / Public Communication + 代表岗位 + 跨方向综合；"
                "公开机构页面自动抓取后进入 staging，冻结仍需人工批准。")
    elif result.get("pipeline") and result.get("used_llm"):
        mode = "五 Agent 链路 · 模型组织 · {0}".format(result.get("model") or "模型")
        note = ("采集、冻结、校验由 Agent 完成；答案由模型基于证据组织。"
                "校验仍是规则重合度抽检（independent=false），不是独立复核。")
    elif result.get("pipeline"):
        mode = "五 Agent 链路 · 规则模式"
        note = "本页由规则模板出稿；校验是规则重合度抽检（independent=false），不是独立复核。"
    elif result.get("used_llm"):
        mode = "模型组织 · {0}".format(result.get("model") or "模型")
        note = "模型只使用下方证据组织语言，未补充证据之外的内容。"
    else:
        mode = "本地汇总 · 未调用模型"
        note = "当前只汇总原文片段并做机翻，不做推理。"
    if any(item.get("text_zh") for item in evidence):
        if result.get("used_llm"):
            note = ("证据表中文为机器翻译，仅供理解；模型回答基于英文原文，"
                    "引用与数字请以英文原文为准。" + note)
        elif "机翻" not in note:
            note = "中文要点为机器翻译，仅供理解；引用与数字请以英文原文为准。" + note

    search_query = (result.get("search_query") or "").strip()
    search_line = ("检索词：{0}".format(html.escape(search_query))
                   if search_query and search_query != result.get("question") else "")
    source_count = len({item.get("source_id") for item in evidence})
    meta = '<div class="meta"><span>{0} 条证据 · {1} 个来源</span><span>{2}</span>{3}</div>'.format(
        len(evidence), source_count, html.escape(mode),
        '<span>{0}</span>'.format(search_line) if search_line else "")

    body = """
<section class="result-head">
  <a class="crumb" href="{back_href}">{back} {back_label}</a>
  <h1>{question}</h1>
  {meta}
</section>
<section class="card result-card">
  <div class="answer">{answer}</div>
  <p class="note">{note}</p>
  <div class="actions">{actions}</div>
</section>
<section class="card">
  <h2 class="card-title">证据清单</h2>
  <p class="card-hint"><span class="level A"></span>A/T1-T2 同行评审/机制性　<span class="level B"></span>B/T2 权威机构/功能性　<span class="level C"></span>C/T3-T4 待核实/弱证据</p>
  {table}
</section>""".format(
        back_href=back_href, back_label=back_label, back=icon("back"),
        question=html.escape(result.get("question", "")),
        meta=meta, answer=_md_to_html(result.get("answer", "")), note=html.escape(note),
        actions="".join(actions), table=table)
    return page("调研结果 · " + result.get("question", "")[:30], body)


def load_kb_records() -> list:
    if not KB_REGISTRY.is_file():
        return []
    records = []
    for line in KB_REGISTRY.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def _md_to_html(text: str) -> str:
    """极简 Markdown 渲染：标题、列表、段落、粗体，够读主题页。"""
    out, in_list = [], False

    def inline(value):
        value = html.escape(value)
        value = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", value)
        value = re.sub(r"`([^`]+)`", r"<code>\1</code>", value)
        return value

    for raw in text.splitlines():
        line = raw.rstrip()
        if not line:
            if in_list:
                out.append("</ul>")
                in_list = False
            continue
        heading = re.match(r"^(#{1,3})\s+(.*)$", line)
        if heading:
            if in_list:
                out.append("</ul>")
                in_list = False
            level = len(heading.group(1))
            out.append("<h{0}>{1}</h{0}>".format(level, inline(heading.group(2))))
            continue
        bullet = re.match(r"^\s*[-*]\s+(.*)$", line)
        if bullet:
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append("<li>{0}</li>".format(inline(bullet.group(1))))
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        out.append("<p>{0}</p>".format(inline(line)))
    if in_list:
        out.append("</ul>")
    return "".join(out)


def topics_page() -> bytes:
    files = sorted(KB_TOPICS.glob("*.md")) if KB_TOPICS.is_dir() else []
    rows = []
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        heading = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
        title = heading.group(1).strip() if heading else path.stem
        rows.append('<li class="hist"><time>{0}</time><a class="q" href="/kb/topic/{1}">{2}</a>'
                    '<span class="meta">主题页</span></li>'.format(
                        path.stem.split("_")[0], html.escape(path.name), html.escape(title)))
    body = """<section class="result-head">
  <a class="crumb" href="/kb">{back} 返回审批台</a>
  <h1>主题页</h1>
  <p class="meta"><span>{n} 个主题页</span><span>每个方向 2 页 + 跨方向 1 页</span></p>
</section>
<section class="card"><ul class="list">{rows}</ul></section>""".format(
        back=icon("back"), n=len(files),
        rows="".join(rows) or '<p class="empty">还没有主题页。</p>')
    return page("知识库主题页", body)


def topic_page(name: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_\-]+\.md", name or ""):
        return page("404", "<h1>404</h1><p>主题页不存在。</p>")
    path = (KB_TOPICS / name).resolve()
    if not path.is_file() or not str(path).startswith(str(KB_TOPICS.resolve())):
        return page("404", "<h1>404</h1><p>主题页不存在。</p>")
    text = path.read_text(encoding="utf-8", errors="replace")
    heading = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    title = heading.group(1).strip() if heading else name
    body = """<section class="result-head">
  <a class="crumb" href="/kb/topics">{back} 返回主题页</a>
  <h1>{title}</h1>
  <p class="meta"><span>{name}</span><span>来自多份来源的综合页</span></p>
</section>
<section class="card topic-body">{content}</section>""".format(
        back=icon("back"), title=html.escape(title), name=html.escape(name),
        content=_md_to_html(text))
    return page(title, body)


def kb_page(message: str = "", ok: bool = True) -> bytes:
    """知识库审批页：staging 批准冻结 / 归档；写操作走 run_cli。"""
    records = load_kb_records()
    head = """<section class="result-head">
  <a class="crumb" href="/">{back} 返回提问</a>
  <h1>知识库审批</h1>
  <p class="meta" style="font-family:inherit"><span>staging 是临时素材</span><span>冻结需人工批准</span><span>冻结后只读</span></p>
</section>""".format(back=icon("back"))

    notice = ""
    if message:
        notice = '<p class="notice {0}">{1}</p>'.format(
            "ok" if ok else "bad", html.escape(message))

    if not records:
        body = head + """<section class="card">
  {notice}
  <p class="empty">知识库还没有条目。先跑一次采集与入库：</p>
  <p class="card-hint" style="font-family:var(--mono);margin-top:8px">cd dispatcher-agent<br>python run_cli.py --pipeline "CPAP adherence" --approve 张三</p>
  <div class="actions"><a class="btn" href="/">返回提问</a></div>
</section>""".format(notice=notice)
        return page("知识库审批", body)

    counts = {}
    for record in records:
        status = record.get("status", "?")
        counts[status] = counts.get(status, 0) + 1
    stats = "　".join("{0} {1}".format(key, value) for key, value in sorted(counts.items()))

    order = {"staging": 0, "frozen": 1, "archived": 2}
    rows = []
    for record in sorted(records, key=lambda r: (order.get(r.get("status"), 9),
                                                 r.get("source_id", ""))):
        sid = html.escape(record.get("source_id", ""))
        status = record.get("status", "?")
        actions = []
        if status == "staging":
            actions.append(
                '<form class="inline-form" method="post" action="/kb/freeze">'
                '<input type="hidden" name="source_id" value="{0}">'
                '<input class="tiny-input" type="text" name="approved_by" placeholder="批准人" required>'
                '<button class="btn small" type="submit">批准冻结</button></form>'.format(sid))
        if status in ("staging", "frozen"):
            actions.append(
                '<form class="inline-form" method="post" action="/kb/archive">'
                '<input type="hidden" name="source_id" value="{0}">'
                '<button class="btn small" type="submit">归档</button></form>'.format(sid))
        rows.append(
            '<tr><td class="src">{0}<span class="sub">{1}</span></td><td>{2}</td>'
            '<td>{3}</td><td>v{4}</td><td>{5}</td></tr>'.format(
                sid, html.escape((record.get("title") or "")[:52]),
                _level(record.get("evidence_level", "C")),
                html.escape(status), record.get("version", 1),
                "".join(actions) or '<span class="empty">—</span>'))

    body = head + """
{notice}
<section class="card">
  <h2 class="card-title">共 {n} 条</h2>
  <p class="card-hint">{stats}</p>
  <p class="card-hint">批准人用于把 staging 冻进基线，不影响提问；Agent 调研时填了才会冻结本轮新采来源。</p>
  <div class="table-wrap">
    <table><thead><tr><th>来源</th><th>等级</th><th>状态</th><th>版本</th><th>操作</th></tr></thead>
    <tbody>{rows}</tbody></table>
  </div>
</section>
<div class="actions">
  <a class="btn" href="/kb/topics">{book} 查看主题页</a>
  <a class="btn" href="/">返回提问</a>
</div>""".format(notice=notice, n=len(records), stats=html.escape(stats),
                     rows="".join(rows), book=icon("file"))
    return page("知识库审批", body)


class Handler(BaseHTTPRequestHandler):
    server_version = "SleepResearchUI/3.0"
    use_llm = True

    def log_message(self, fmt, *args):        # 只打一行简短访问日志
        sys.stderr.write("[web] " + fmt % args + "\n")

    def _send(self, data: bytes, status: int = 200, content_type: str = "text/html; charset=utf-8",
              extra_headers: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    # ---------------------------------------------------------- GET
    def do_GET(self):                                        # noqa: N802
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path == "/":
            params = urllib.parse.parse_qs(parsed.query)
            query = (params.get("q") or [""])[0]
            return self._send(home(query))

        if parsed.path == "/kb":
            return self._send(kb_page())

        if parsed.path == "/kb/topics":
            return self._send(topics_page())

        if parsed.path.startswith("/kb/topic/"):
            name = urllib.parse.unquote(parsed.path[len("/kb/topic/"):])
            return self._send(topic_page(name))

        if parsed.path == "/health":
            return self._send(b'{"status":"ok"}', content_type="application/json")

        if parsed.path.startswith("/report/"):
            stamp = parsed.path[len("/report/"):].strip("/")
            data = load_report(stamp)
            if not data:
                return self._send(page("404", "<h1>404</h1><p>找不到这份历史报告。</p>"),
                                  status=404)
            return self._send(result_page(data))

        if parsed.path.startswith("/download/"):
            return self._serve_file(parsed.path[len("/download/"):])

        if parsed.path == "/favicon.ico":
            return self._send(b"", status=204)

        return self._send(page("404", "<h1>404</h1><p>没有这个页面。</p>"), status=404)

    def _serve_file(self, raw_name: str):
        name = urllib.parse.unquote(raw_name)
        if not FILE_PATTERN.match(name):
            return self._send(page("404", "<h1>404</h1><p>文件不存在。</p>"), status=404)

        path = (OUTPUT / name).resolve()
        # 双保险：正则已经限制了文件名，这里再确认最终路径没逃出 output/
        if not str(path).startswith(str(OUTPUT.resolve())) or not path.is_file():
            return self._send(page("404", "<h1>404</h1><p>文件不存在。</p>"), status=404)

        content_type = "application/pdf" if path.suffix == ".pdf" else "text/markdown; charset=utf-8"
        disposition = "attachment" if path.suffix == ".pdf" else "inline"
        return self._send(
            path.read_bytes(),
            content_type=content_type,
            extra_headers={"Content-Disposition": '{0}; filename="{1}"'.format(disposition, name)},
        )

    # ---------------------------------------------------------- POST
    def do_POST(self):                                       # noqa: N802
        path = urllib.parse.urlparse(self.path).path

        if path in ("/kb/freeze", "/kb/archive"):
            return self._kb_action("freeze" if path.endswith("freeze") else "archive")

        if path != "/ask":
            return self._send(page("404", "<h1>404</h1>"), status=404)

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        fields = urllib.parse.parse_qs(raw)
        question = (fields.get("q") or [""])[0].strip()
        mode = (fields.get("mode") or ["agent"])[0].strip()
        if mode not in ("agent", "quick"):
            mode = "agent"
        use_pipeline = mode == "agent" or (fields.get("pipeline") or [""])[0] == "1"
        approve = (fields.get("approve") or [""])[0].strip()
        model = (fields.get("model") or [""])[0].strip()

        if not question:
            return self._send(home(error="请先输入一个问题。"), status=400)

        search_query = to_english_query(question)
        try:
            if mode == "industry":
                result = _get_industry_report()(question, model=model)
            else:
                result = answer_question(question, top_k=6, use_llm=self.use_llm,
                                         make_pdf=True, pipeline=use_pipeline,
                                         approve=approve, search_query=search_query,
                                         model=model)
        except Exception as exc:                             # noqa: BLE001
            import traceback
            traceback.print_exc()
            return self._send(
                page("出错了", "<section class='result-head'><h1>生成失败</h1></section>"
                              "<section class='card'><p class='notice bad'>{0}: {1}</p>"
                              "<a class='btn' href='/'>返回提问</a></section>".format(
                                  html.escape(type(exc).__name__), html.escape(str(exc)))),
                status=500,
            )

        # 内嵌 JS 跳转到结果页（避免 document.write 毁页面）
        stamp = Path(result.get("md_path", "")).stem.replace("_report", "")
        redirect_url = "/report/" + stamp if stamp else "/"
        body = "<!doctype html><meta charset=utf-8><script>location.href='{0}';</script>".format(redirect_url)
        return self._send(body.encode("utf-8"))

    def _kb_action(self, action: str):
        """审批操作统一走 knowledge-agent 的 run_cli，不在网页里直接改文件。"""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        fields = urllib.parse.parse_qs(
            self.rfile.read(length).decode("utf-8", errors="replace"))
        source_id = (fields.get("source_id") or [""])[0].strip()
        approver = (fields.get("approved_by") or [""])[0].strip()

        if not re.fullmatch(r"(?:SRC|S)\d{3}", source_id):
            return self._send(kb_page("source_id 不合法：{0}".format(source_id), False),
                              status=400)
        if not KNOWLEDGE_CLI.is_file():
            return self._send(kb_page("知识库入口不存在：{0}".format(KNOWLEDGE_CLI), False),
                              status=500)

        command = [sys.executable, str(KNOWLEDGE_CLI)]
        if action == "freeze":
            command += ["--freeze", source_id, "--by", approver]
        else:
            command += ["--archive", source_id]

        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        completed = subprocess.run(command, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace",
                                   cwd=str(ROOT), env=env, timeout=60)
        message = (completed.stdout or completed.stderr or "").strip() or "（无输出）"
        ok = completed.returncode == 0
        return self._send(kb_page(message, ok), status=200 if ok else 400)


def main() -> int:
    import time as _time
    _t0 = _time.time()
    ap = argparse.ArgumentParser(description="本地网页窗口：提问并下载 PDF 报告")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-llm", action="store_true", help="不调用模型，只做本地原文汇总")
    args = ap.parse_args()

    Handler.use_llm = not args.no_llm
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True  # 关闭时不等工作线程，立即退出
    elapsed = _time.time() - _t0
    print("已启动（{0:.1f}s）：http://{1}:{2}/".format(elapsed, args.host, args.port))
    print("模型组织答案：{0}".format("开启（需 DASHSCOPE_API_KEY）" if Handler.use_llm else "关闭"))
    print("按 Ctrl+C 停止。双击 启动网页.cmd 可一键启动。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())