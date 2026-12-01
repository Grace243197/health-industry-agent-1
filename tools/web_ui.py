# -*- coding: utf-8 -*-
"""
web_ui.py · 本地网页窗口：提问 → 答案 → 下载 PDF 报告

为什么用标准库：
  这个页面只是把 `ask_report` 包一层，不需要框架。`http.server` 足够，
  也不用为了演示再装 FastAPI/Flask。

启动：
  python tools/web_ui.py                     # http://127.0.0.1:8000
  python tools/web_ui.py --port 8080
  python tools/web_ui.py --no-llm            # 只做本地汇总，不调模型

安全边界：
  - 默认只监听 127.0.0.1，不给同网段访问；
  - /download/ 只放行 `output/` 下形如 `<时间戳>_report.pdf|md` 的文件，
    其余路径一律 404，避免被拿来读任意文件。
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ask_report import OUTPUT, ROOT, answer_question

FILE_PATTERN = re.compile(r"^\d{8}-\d{6}_report\.(pdf|md)$")
KNOWLEDGE_CLI = ROOT / "knowledge-agent" / "run_cli.py"
KB_REGISTRY = ROOT / "knowledge-agent" / "knowledge_base" / "registry.jsonl"

STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body { margin: 0; padding: 32px 20px; font-family: "Microsoft YaHei", "PingFang SC", system-ui, sans-serif;
       background: #f6f7f9; color: #1f2328; line-height: 1.7; }
main { max-width: 860px; margin: 0 auto; }
h1 { font-size: 22px; margin: 0 0 6px; }
.sub { color: #6b7280; font-size: 13px; margin-bottom: 22px; }
.card { background: #fff; border: 1px solid #e5e7eb; border-radius: 12px; padding: 20px 22px; margin-bottom: 18px; }
form { display: flex; gap: 10px; flex-wrap: wrap; }
input[type=text] { flex: 1 1 420px; min-width: 240px; padding: 12px 14px; font-size: 15px;
                   border: 1px solid #d1d5db; border-radius: 8px; }
button { padding: 12px 20px; font-size: 15px; border: 0; border-radius: 8px;
         background: #2563eb; color: #fff; cursor: pointer; }
button:hover { background: #1d4ed8; }
.answer { white-space: pre-wrap; font-size: 15px; }
.tag { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 12px;
       background: #eef2ff; color: #3730a3; margin-right: 6px; }
.tag.C { background: #fef3c7; color: #92400e; }
.tag.B { background: #dbeafe; color: #1e40af; }
.tag.A { background: #dcfce7; color: #166534; }
table { width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 10px; }
th, td { border-bottom: 1px solid #eceff3; padding: 8px 6px; text-align: left; vertical-align: top; }
th { color: #6b7280; font-weight: 600; }
.btn { display: inline-block; margin: 14px 10px 0 0; padding: 11px 18px; border-radius: 8px;
       background: #059669; color: #fff; text-decoration: none; font-size: 15px; }
.btn:hover { background: #047857; }
.btn.ghost { background: #eef2f7; color: #334155; }
.btn.ghost:hover { background: #e2e8f0; }
.empty { color: #9ca3af; font-size: 13px; }
.opt { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: #374151; }
.opt input[type=text] { padding: 8px 10px; font-size: 13px; border: 1px solid #d1d5db; border-radius: 6px; width: 140px; }
.row { display: flex; gap: 18px; flex-wrap: wrap; align-items: center; width: 100%; margin-top: 10px; }
.mini { width: 96px; padding: 5px 8px; font-size: 12px; border: 1px solid #d1d5db; border-radius: 6px; }
.tiny { padding: 5px 10px; font-size: 12px; margin: 0; }
pre.answer { background: #f8fafc; border: 1px solid #eef2f7; border-radius: 8px; padding: 10px 12px; overflow-x: auto; }
ul.recent { margin: 6px 0 0; padding-left: 18px; font-size: 13px; }
ul.recent a { color: #2563eb; text-decoration: none; }
footer { color: #9ca3af; font-size: 12px; margin-top: 28px; text-align: center; }
"""


def page(title: str, body: str) -> bytes:
    return ("""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{0}</title><style>{1}</style></head>
<body><main>{2}
<footer>成人睡眠监测 · 多 Agent 调研体系 ｜ 本地运行，不对外网开放</footer>
</main></body></html>""").format(html.escape(title), STYLE, body).encode("utf-8")


def recent_reports(limit: int = 8) -> str:
    if not OUTPUT.is_dir():
        return '<p class="empty">还没有生成过报告。</p>'
    files = sorted(OUTPUT.glob("*_report.pdf"), reverse=True)[:limit]
    if not files:
        return '<p class="empty">还没有生成过报告。</p>'
    items = "\n".join(
        '<li><a href="/download/{0}">{0}</a></li>'.format(html.escape(f.name)) for f in files)
    return '<ul class="recent">{0}</ul>'.format(items)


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


def kb_page(message: str = "", ok: bool = True) -> bytes:
    """知识库审批页：把 staging 条目批准冻结 / 归档。"""
    records = load_kb_records()
    head = "<h1>知识库审批</h1><p class='sub'>staging 是临时素材；冻结进 frozen 需要人工批准，批准后只读。</p>"

    if not records:
        body = head + """
<div class="card">
  <p class="empty">知识库还没有条目。先跑一次采集与入库：</p>
  <pre class="answer">cd dispatcher-agent
python run_cli.py --pipeline "CPAP adherence" --approve 张三</pre>
  <a class="btn ghost" href="/">返回</a>
</div>"""
        return page("知识库审批", body)

    counts = {}
    for record in records:
        status = record.get("status", "?")
        counts[status] = counts.get(status, 0) + 1
    stats = "，".join("{0} {1}".format(key, value) for key, value in sorted(counts.items()))

    order = {"staging": 0, "frozen": 1, "archived": 2}
    rows = []
    for record in sorted(records, key=lambda r: (order.get(r.get("status"), 9),
                                                 r.get("source_id", ""))):
        sid = html.escape(record.get("source_id", ""))
        status = record.get("status", "?")
        actions = []
        if status == "staging":
            actions.append(
                '<form method="post" action="/kb/freeze" style="display:flex;gap:6px;margin:0">'
                '<input type="hidden" name="source_id" value="{0}">'
                '<input class="mini" type="text" name="approved_by" placeholder="批准人" required>'
                '<button class="btn tiny" type="submit">批准冻结</button></form>'.format(sid))
        if status in ("staging", "frozen"):
            actions.append(
                '<form method="post" action="/kb/archive" style="margin:6px 0 0">'
                '<input type="hidden" name="source_id" value="{0}">'
                '<button class="btn ghost tiny" type="submit">归档</button></form>'.format(sid))
        rows.append(
            "<tr><td>{0}</td><td>{1}</td><td><span class='tag {2}'>{2}</span></td>"
            "<td>{3}</td><td>{4}</td><td>{5}</td></tr>".format(
                sid, html.escape(record.get("title", "")[:48]),
                html.escape(record.get("evidence_level", "C")),
                html.escape(status), record.get("version", 1),
                "".join(actions) or '<span class="empty">—</span>'))

    notice = ""
    if message:
        color = "#065f46" if ok else "#b91c1c"
        notice = "<div class='card' style='color:{0}'>{1}</div>".format(
            color, html.escape(message))

    body = head + """
{notice}
<div class="card">
  <strong style="font-size:14px">共 {n} 条（{stats}）</strong>
  <table>
    <thead><tr><th>source_id</th><th>标题</th><th>等级</th><th>状态</th><th>版本</th><th>操作</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>
</div>
<div class="card"><a class="btn ghost" href="/">返回提问页</a></div>""".format(
        notice=notice, n=len(records), stats=html.escape(stats), rows="".join(rows))
    return page("知识库审批", body)


def home(error: str = "") -> bytes:
    error_html = '<p style="color:#b91c1c;font-size:13px">{0}</p>'.format(html.escape(error)) if error else ""
    body = """
<h1>问一个问题，拿一份带证据的报告</h1>
<p class="sub">在本地知识库里检索原文 → 生成答案 → 导出 PDF 下载。检索不联网；未配置模型密钥时只做原文汇总。</p>
<div class="card">
  {error}
  <form method="post" action="/ask">
    <input type="text" name="q" placeholder="例如：CPAP adherence cardiovascular outcomes" autofocus>
    <button type="submit">生成报告</button>
    <div class="row">
      <label class="opt"><input type="checkbox" name="pipeline" value="1">
        五 Agent 链路（采集→知识库→生成→校验）</label>
      <label class="opt">批准人
        <input type="text" name="approve" placeholder="冻结基线必须填">
      </label>
    </div>
    <p class="empty" style="margin:6px 0 0">链路模式会真实联网检索；批准人为空时会在冻结这一步被人工闸门拦下。</p>
  </form>
  <p class="empty" style="margin:12px 0 0">首次使用：把 PDF 放进 <code>inbox/pdfs/</code>，先跑 <code>python tools/ingest.py --run-id demo</code>。</p>
</div>
<div class="card">
  <strong style="font-size:14px">最近的报告</strong>
  {recent}
</div>
<div class="card">
  <strong style="font-size:14px">知识库审批</strong>
  <p class="empty" style="margin:6px 0 10px">查看 staging / frozen 条目，批准冻结或归档（冻结必须填批准人）。</p>
  <a class="btn ghost" href="/kb">进入审批页</a>
</div>""".format(error=error_html, recent=recent_reports())
    return page("睡眠监测调研 · 提问与报告", body)


def result_page(result: dict) -> bytes:
    if result.get("failed"):
        body = """
<h1>链路中止</h1>
<div class="card">
  <div class="answer">{0}</div>
  <a class="btn ghost" href="/">返回</a>
</div>""".format(html.escape(result.get("answer", "")))
        return page("链路中止", body)

    evidence_rows = []
    for index, item in enumerate(result["evidence"], 1):
        snippet = html.escape(item["text"])
        if len(snippet) > 220:
            snippet = snippet[:220] + "…"
        evidence_rows.append(
            "<tr><td>{0}</td><td>{1}<br><span class='empty'>{2}</span></td>"
            "<td><span class='tag {3}'>{3}</span></td><td>{4}</td></tr>".format(
                index, html.escape(item["source_id"]),
                html.escape(item["title"][:40]), html.escape(item["evidence_level"]), snippet))

    table = ""
    if evidence_rows:
        table = ('<table><thead><tr><th>#</th><th>来源</th><th>等级</th><th>原文片段</th>'
                 '</tr></thead><tbody>{0}</tbody></table>').format("".join(evidence_rows))
    else:
        table = '<p class="empty">没有命中任何原文。请先入库资料，或换一组关键词。</p>'

    pdf_name = Path(result["pdf_path"]).name if result["pdf_path"] else ""
    md_name = Path(result["md_path"]).name
    download = ""
    if pdf_name:
        download = '<a class="btn" href="/download/{0}">下载 PDF 报告</a>'.format(
            html.escape(pdf_name))
    download += '<a class="btn ghost" href="/download/{0}">查看 Markdown</a>'.format(
        html.escape(md_name))
    download += '<a class="btn ghost" href="/">再问一个</a>'

    if result.get("pipeline"):
        mode = "五 Agent 链路（规则模式，未调用模型）"
    else:
        mode = "模型组织（仅限证据）" if result["used_llm"] else "本地汇总（未调用模型）"
    body = """
<h1>{q}</h1>
<p class="sub">命中 {n} 条来源 ｜ {mode}</p>
<div class="card">
  <div class="answer">{answer}</div>
  {download}
</div>
<div class="card">
  <strong style="font-size:14px">证据清单</strong>
  {table}
</div>""".format(
        q=html.escape(result["question"]),
        n=len(result["evidence"]),
        mode=html.escape(mode),
        answer=html.escape(result["answer"]),
        download=download,
        table=table,
    )
    return page("调研结果 · " + result["question"][:30], body)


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
            return self._send(home())

        if parsed.path == "/kb":
            return self._send(kb_page())

        if parsed.path == "/health":
            return self._send(b'{"status":"ok"}', content_type="application/json")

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
        use_pipeline = (fields.get("pipeline") or [""])[0] == "1"
        approve = (fields.get("approve") or [""])[0].strip()

        if not question:
            return self._send(home("请先输入一个问题。"), status=400)

        try:
            result = answer_question(question, top_k=6, use_llm=self.use_llm, make_pdf=True,
                                     pipeline=use_pipeline, approve=approve)
        except Exception as exc:                             # noqa: BLE001
            return self._send(
                page("出错了", "<h1>生成失败</h1><p>{0}: {1}</p><p><a href='/'>返回</a></p>".format(
                    html.escape(type(exc).__name__), html.escape(str(exc)))),
                status=500,
            )

        return self._send(result_page(result))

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

        if not re.fullmatch(r"SRC\d{3}", source_id):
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
    ap = argparse.ArgumentParser(description="本地网页窗口：提问并下载 PDF 报告")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-llm", action="store_true", help="不调用模型，只做本地原文汇总")
    args = ap.parse_args()

    Handler.use_llm = not args.no_llm
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print("已启动：http://{0}:{1}/".format(args.host, args.port))
    print("模型组织答案：{0}".format("开启（需 DASHSCOPE_API_KEY）" if Handler.use_llm else "关闭"))
    print("按 Ctrl+C 停止。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())