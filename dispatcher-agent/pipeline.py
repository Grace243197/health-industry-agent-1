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


def _first_staging_id(config, prefer_level="A", only_ids=None):
    """取一条 staging。only_ids 给定时只在本轮新采集的编号里选，防止冻结上一轮遗留来源。"""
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
    if only_ids is not None:
        wanted = set(only_ids)
        staging = [r for r in staging if r.get("source_id") in wanted]
    for record in staging:
        if record.get("evidence_level") == prefer_level:
            return record.get("source_id", "")
    return staging[0].get("source_id", "") if staging else ""


def _harvest_payload(stdout):
    """采集 CLI 的 --json 只打一行；容忍前面混入日志行。"""
    for line in reversed((stdout or "").strip().splitlines()):
        line = line.strip()
        if not (line.startswith("{") and line.endswith("}")):
            continue
        try:
            return json.loads(line)
        except ValueError:
            continue
    return {}


CLAIM_ROW = re.compile(r"^\|\s*\d+\s*\|(.+?)\|\s*((?:SRC|S)\d{3})\s*\|")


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


def run_pipeline(config, topic, approve="", limit=3, make_pdf=True, search_query=""):
    """topic 是报告标题（用户原问题）；search_query 可选，用于中文提问先转英文检索。"""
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

    # 1) 采集（--json 让调度拿到本轮新来源编号，供冻结与去重核对）
    harvest_query = (search_query or topic).strip() or topic
    outcome = execute(config, "采集 Agent", paths["collector"],
                      ["--harvest", harvest_query, "--limit", str(max(1, limit)), "--json"])
    if not record("collect", outcome):
        return {"ok": False, "stage": "collect", "steps": steps,
                "message": "采集阶段失败，链路中止（不伪造后续产物）"}
    payload = _harvest_payload(outcome["stdout"])
    new_ids = [card.get("source_id") for card in payload.get("cards", [])
               if card.get("source_id")]
    duplicate_count = len(payload.get("duplicates", []))
    notes = []
    if harvest_query != topic:
        notes.append("检索词：{0}".format(harvest_query))
    if duplicate_count:
        notes.append("采集阶段 URL/PMID 重复跳过 {0} 条".format(duplicate_count))

    # 2) 入库
    outcome = execute(config, "知识库 Agent", paths["knowledge"], ["--ingest"])
    if not record("ingest", outcome):
        return {"ok": False, "stage": "ingest", "steps": steps,
                "message": "入库阶段失败，链路中止"}

    # 3) 人工冻结（必须显式给批准人；只冻结本轮新采到的条目）
    source_id = _first_staging_id(config, only_ids=new_ids) if new_ids else ""
    if not new_ids:
        steps.append({"stage": "freeze", "ok": True, "returncode": 0,
                      "stdout": "本轮无新增来源（重复 {0} 条），复用已有 baseline".format(
                          duplicate_count), "stderr": ""})
        frozen_id = ""
        notes.append("本轮无新增来源，冻结步骤跳过并复用已有基线")
    elif approve and source_id:
        outcome = execute(config, "知识库 Agent", paths["knowledge"],
                          ["--freeze", source_id, "--by", approve])
        if not record("freeze", outcome):
            return {"ok": False, "stage": "freeze", "steps": steps,
                    "message": "冻结被拒绝（人工闸门），链路中止"}
        frozen_id = source_id
    elif approve:
        steps.append({"stage": "freeze", "ok": True, "returncode": 0,
                      "stdout": "本轮新来源均已入库或已冻结，无待冻结 staging", "stderr": ""})
        frozen_id = ""
        notes.append("本轮新来源无待冻结条目，复用已有基线")
    else:
        steps.append({"stage": "freeze", "ok": False, "returncode": None,
                      "stdout": "", "stderr": "未提供 --approve，跳过冻结"})
        frozen_id = ""

    # 4) 出稿（双源强制：没有 frozen 会被拒绝）
    outcome = execute(config, "生成 Agent", paths["generator"],
                      ["--draft", harvest_query, "--limit", str(max(2, limit * 2))])
    if not record("draft", outcome):
        return {"ok": False, "stage": "draft", "steps": steps,
                "message": "生成阶段失败（未通过双源强制或无可引用素材）"}
    match = GENERATED_RE.search(outcome["stdout"])
    report_md = match.group(1).strip() if match else ""

    # 5) 校验（规则预检）：先准备本次 claims 与原文，再用 --json 拿机器可读结果
    claims_dir, claim_count, copied = _prepare_verification(config, report_md)

    def run_verify():
        outcome = execute(config, "校验 Agent", paths["verifier"],
                          ["--precheck", "--claims", str(claims_dir), "--json"])
        record("verify", outcome)
        try:
            return json.loads((outcome["stdout"] or "").strip().splitlines()[-1])
        except (ValueError, IndexError):
            return []

    results = run_verify()
    rejected = _plan_rollback(results)

    # 5.1) 被驳回 → 排除问题来源重写一次，再复核。只回退一次。
    rolled_back = False
    if rejected:
        steps.append({"stage": "rollback_plan", "ok": True, "returncode": 0,
                      "stdout": "被驳回来源：{0}".format("、".join(rejected)), "stderr": ""})
        outcome = execute(config, "生成 Agent", paths["generator"],
                          ["--draft", harvest_query, "--limit", str(max(2, limit * 2)),
                           "--exclude", ",".join(rejected)])
        if record("redraft", outcome):
            match = GENERATED_RE.search(outcome["stdout"])
            redraft_md = match.group(1).strip() if match else report_md
            if redraft_md:
                report_md = redraft_md
                claims_dir, claim_count, copied = _prepare_verification(config, report_md)
                results = run_verify()
                rolled_back = True
        if not rolled_back:
            steps.append({"stage": "redraft", "ok": False, "returncode": None,
                          "stdout": "", "stderr": "重写失败，保留首版报告"})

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

    remaining = _plan_rollback(results)
    verdicts = _count_verdicts(results)
    message = "链路完成"
    if remaining:
        message = "二次校验仍驳回（{0}），已停止回退，请人工复核".format("、".join(remaining))
    notes.append("校验为规则重合度抽检（independent=false），不是独立复核")

    return {
        "ok": True,
        "steps": steps,
        "frozen_id": frozen_id,
        "report_md": report_md,
        "report_pdf": pdf_path,
        "verdicts": verdicts,
        "claims": claim_count,
        "sources_copied": copied,
        "rejected": rejected,
        "rolled_back": rolled_back,
        "remaining_rejected": remaining,
        "new_source_ids": new_ids,
        "duplicates": duplicate_count,
        "notes": notes,
        "rule_precheck": True,
        "message": message,
    }


def _plan_rollback(results):
    """哪些来源需要从重写里剔除：预检判 contradicted 的条目所属 source_id。"""
    rejected = set()
    for item in results or []:
        if item.get("verdict") != "contradicted":
            continue
        for source_id in item.get("source_ids") or []:
            rejected.add(source_id)
    return sorted(rejected)


def _count_verdicts(results):
    counts = {}
    for item in results or []:
        verdict = item.get("verdict")
        if verdict:
            counts[verdict] = counts.get(verdict, 0) + 1
    return counts