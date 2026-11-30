# -*- coding: utf-8 -*-
"""
pipeline.py · 脚本模式全链路（采集 → 知识库 → 生成 → 校验 → PDF）

为什么需要它：
  模型模式下调度一次只路由一个目标，跑完整条链要好几轮对话；没有 API key 时
  更是走不动。--pipeline 用确定性流程把四段串起来，每段仍调用对应 Agent 的
  run_cli.py（隔离不变），只是由脚本决定顺序。

人工闸门不绕过：冻结必须由命令行显式传 --approve <姓名>；
不传就跳过冻结，而生成 Agent 的双源强制会因此拒绝出稿 —— 这是预期行为。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from agent.tools import execute

GENERATED_RE = re.compile(r"已生成：(.+?)(?:（|$)")


def _first_staging_id(config, prefer_level="A"):
    registry = config.project_path(
        "KB_REGISTRY", "knowledge-agent/knowledge_base/registry.jsonl")
    if not registry.is_file():
        return ""
    records = []
    for line in registry.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    staging = [r for r in records if r.get("status") == "staging"]
    for record in staging:
        if record.get("evidence_level") == prefer_level:
            return record.get("source_id", "")
    return staging[0].get("source_id", "") if staging else ""


CLAIM_ROW = re.compile(r"^\|\s*\d+\s*\|(.+?)\|\s*(SRC\d{3})\s*\|")


def _prepare_verification(config, report_md):
    """把本次报告的证据索引变成 claims，并把知识库原文同步给校验 Agent。

    不这么做的话，--precheck 会去校验上一次留下的旧断言，属于假验证。
    """
    kb_dir = config.project_path("KB_DIR", "knowledge-agent/knowledge_base")
    verify_dir = config.project_root / "verify-agent"
    sources_dir = verify_dir / "sources"
    claims_dir = verify_dir / "claims" / "pipeline"
    sources_dir.mkdir(parents=True, exist_ok=True)
    claims_dir.mkdir(parents=True, exist_ok=True)

    copied = 0
    for folder in ("frozen", "staging"):
        for path in (kb_dir / folder).glob("*.md"):
            target = sources_dir / path.name
            target.write_bytes(path.read_bytes())
            copied += 1

    claims = []
    report = Path(report_md)
    if report.is_file():
        for line in report.read_text(encoding="utf-8").splitlines():
            match = CLAIM_ROW.match(line.strip())
            if not match:
                continue
            claim_text = match.group(1).strip().replace("|", " ")[:120]
            claims.append({
                "claim_id": "PIPE_{0:03d}".format(len(claims) + 1),
                "statement": claim_text,
                "source_id": [match.group(2)],
            })

    payload = claims_dir / "claims_pipeline.json"
    payload.write_text(json.dumps(claims, ensure_ascii=False, indent=2), encoding="utf-8")
    return claims_dir, len(claims), copied


def run_pipeline(config, topic, approve="", limit=3, make_pdf=True):
    paths = {
        "collector": config.project_path("COLLECTOR_RUN_CLI",
                                         "research-collector-agent/run_cli.py"),
        "knowledge": config.project_path("KNOWLEDGE_RUN_CLI",
                                         "knowledge-agent/run_cli.py"),
        "generator": config.project_path("GENERATOR_RUN_CLI",
                                         "generator-agent/run_cli.py"),
        "verifier": config.project_path("VERIFIER_RUN_CLI",
                                        "verify-agent/run_cli.py"),
    }
    steps = []

    def record(name, outcome):
        steps.append({"stage": name, "ok": outcome["ok"],
                      "returncode": outcome["returncode"],
                      "stdout": outcome["stdout"][:800],
                      "stderr": outcome["stderr"][:400]})
        return outcome["ok"]

    # 1) 采集
    outcome = execute(config, "采集 Agent", paths["collector"],
                      ["--harvest", topic, "--limit", str(max(1, limit))])
    if not record("collect", outcome):
        return {"ok": False, "stage": "collect", "steps": steps,
                "message": "采集阶段失败，链路中止（不伪造后续产物）"}

    # 2) 入库
    outcome = execute(config, "知识库 Agent", paths["knowledge"], ["--ingest"])
    if not record("ingest", outcome):
        return {"ok": False, "stage": "ingest", "steps": steps,
                "message": "入库阶段失败，链路中止"}

    # 3) 人工冻结（必须显式给批准人）
    if approve:
        source_id = _first_staging_id(config)
        if not source_id:
            return {"ok": False, "stage": "freeze", "steps": steps,
                    "message": "没有 staging 条目可冻结"}
        outcome = execute(config, "知识库 Agent", paths["knowledge"],
                          ["--freeze", source_id, "--by", approve])
        if not record("freeze", outcome):
            return {"ok": False, "stage": "freeze", "steps": steps,
                    "message": "冻结被拒绝（人工闸门），链路中止"}
        frozen_id = source_id
    else:
        steps.append({"stage": "freeze", "ok": False, "returncode": None,
                      "stdout": "", "stderr": "未提供 --approve，跳过冻结"})
        frozen_id = ""

    # 4) 出稿（双源强制：没有 frozen 会被拒绝）
    outcome = execute(config, "生成 Agent", paths["generator"],
                      ["--draft", topic, "--limit", str(max(2, limit * 2))])
    if not record("draft", outcome):
        return {"ok": False, "stage": "draft", "steps": steps,
                "message": "生成阶段失败（未通过双源强制或无可引用素材）"}
    match = GENERATED_RE.search(outcome["stdout"])
    report_md = match.group(1).strip() if match else ""

    # 5) 校验（规则预检，不调用模型）：先准备本次 claims 与原文
    claims_dir, claim_count, copied = _prepare_verification(config, report_md)
    outcome = execute(config, "校验 Agent", paths["verifier"],
                      ["--precheck", "--claims", str(claims_dir)])
    record("verify", outcome)
    verify_stdout = outcome["stdout"]

    # 6) PDF
    pdf_path = ""
    if make_pdf and report_md:
        tool = config.project_root / "tools" / "report_pdf.py"
        env_pdf = dict(os.environ)
        env_pdf["PYTHONIOENCODING"] = "utf-8"
        completed = subprocess.run(
            [sys.executable, str(tool), report_md],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=str(config.project_root), env=env_pdf)
        if completed.returncode == 0:
            candidate = Path(report_md).with_suffix(".pdf")
            pdf_path = str(candidate) if candidate.is_file() else ""
            steps.append({"stage": "pdf", "ok": True, "returncode": 0,
                          "stdout": completed.stdout[:300], "stderr": ""})
        else:
            steps.append({"stage": "pdf", "ok": False, "returncode": completed.returncode,
                          "stdout": "", "stderr": completed.stderr[:300]})

    verdicts = _summarize_verdicts(verify_stdout)
    return {
        "ok": True,
        "steps": steps,
        "frozen_id": frozen_id,
        "report_md": report_md,
        "report_pdf": pdf_path,
        "verify_stdout": verify_stdout,
        "verdicts": verdicts,
        "claims": claim_count,
        "sources_copied": copied,
        "message": "链路完成",
    }


def _summarize_verdicts(stdout: str) -> dict:
    """从 --precheck 的表格里数一下四种结论各多少条。"""
    counts = {}
    for line in (stdout or "").splitlines():
        for verdict in ("verified", "partially_supported", "contradicted", "insufficient"):
            if verdict in line:
                counts[verdict] = counts.get(verdict, 0) + 1
                break
    return counts