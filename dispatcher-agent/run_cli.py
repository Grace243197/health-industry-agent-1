# -*- coding: utf-8 -*-
"""
调度 Agent 命令行入口

  python run_cli.py --check
  python run_cli.py --task "调研成人睡眠监测行业并出一份带证据索引的报告"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from agent import Agent                      # noqa: E402
from agent.config import Config              # noqa: E402

# 任务书写"6 个工具"，其中 read_file/list_dir 合称一项，实际注册 7 个函数
EXPECTED_TOOLS = {"run_collector", "run_knowledge", "run_generator", "run_verifier",
                  "list_agents", "read_file", "list_dir"}

DOWNSTREAM = (
    ("采集", "COLLECTOR_RUN_CLI", "research-collector-agent/run_cli.py"),
    ("知识库", "KNOWLEDGE_RUN_CLI", "knowledge-agent/run_cli.py"),
    ("生成", "GENERATOR_RUN_CLI", "generator-agent/run_cli.py"),
    ("校验", "VERIFIER_RUN_CLI", "verify-agent/run_cli.py"),
)


def do_check() -> int:
    config = Config()
    agent = Agent(config=config, offline=True)
    print(agent.describe())

    names = set(agent.tools.names())
    problems = []
    if names != EXPECTED_TOOLS:
        problems.append("工具集与任务书不一致：多出 {0}，缺少 {1}".format(
            names - EXPECTED_TOOLS, EXPECTED_TOOLS - names))
    for name in names:
        if name not in agent.system_prompt:
            problems.append("提示词里没有提到已注册工具：{0}".format(name))

    print("下游入口 :")
    missing = 0
    for label, key, default in DOWNSTREAM:
        path = config.project_path(key, default)
        exists = path.is_file()
        missing += 0 if exists else 1
        print("  {0:<6}{1}  {2}".format(label, path, "存在" if exists else "缺失"))

    print("审计目录 : {0}".format(config.extra_dirs.get("audit")))

    if problems:
        print("\n[FAIL] 发现 {0} 个问题：".format(len(problems)))
        for item in problems:
            print("  - " + item)
        return 1

    if missing:
        print("\n[WARN] 有 {0} 个下游入口缺失：调度会如实报「调用失败」，不会伪造产出。".format(missing))
    print("\n[OK] 自检通过（未联网、未消耗额度）。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="成人睡眠监测调研 · 总调度")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--task", default=None)
    parser.add_argument("--pipeline", default=None,
                        help="脚本模式全链路：采集→知识库→生成→校验→PDF（不使用模型）")
    parser.add_argument("--approve", default="",
                        help="--pipeline 时的人工批准人姓名；不传则跳过冻结，生成会被双源强制拒绝")
    parser.add_argument("--limit", type=int, default=3, help="--pipeline 采集几条来源")
    parser.add_argument("--search-query", default="",
                        help="--pipeline 的检索词（报告标题仍用 --pipeline 的原问题）")
    parser.add_argument("--no-pdf", action="store_true", help="--pipeline 不导出 PDF")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    if args.check:
        return do_check()

    if args.pipeline is not None:
        from pipeline import run_pipeline
        outcome = run_pipeline(Config(), args.pipeline, args.approve,
                               args.limit, not args.no_pdf, args.search_query)
        print("== 链路执行 ==")
        for step in outcome["steps"]:
            print("  [{0}] {1}".format("OK" if step["ok"] else "--", step["stage"]))
        if not outcome["ok"]:
            print("\n中止于 {0}：{1}".format(outcome["stage"], outcome["message"]))
            return 3
        print("\n报告：{0}".format(outcome["report_md"]))
        print("PDF ：{0}".format(outcome["report_pdf"] or "（未生成）"))
        if outcome.get("new_source_ids"):
            print("本轮来源：{0}".format("、".join(outcome["new_source_ids"])))
        for note in outcome.get("notes", []):
            print("说明：{0}".format(note))
        if outcome["verdicts"]:
            print("预检分布：{0}".format(outcome["verdicts"]))
        return 0

    if not args.task:
        parser.print_help()
        return 2

    agent = Agent(offline=args.offline)
    result = agent.run(args.task, verbose=args.verbose)

    print("\n[回答]\n" + result.answer)
    print("\n[运行摘要]")
    for key, value in result.summary():
        print("  {0}: {1}".format(key, value))
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())