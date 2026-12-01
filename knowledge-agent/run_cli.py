# -*- coding: utf-8 -*-
"""
知识库 Agent 命令行入口

  python run_cli.py --check
  python run_cli.py --task "预处理 research-collector-agent/sources/SRC001.md"
  python run_cli.py --task "把 SRC001 冻结进基线库，批准人：张三"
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
from agent.knowledge import KnowledgeBase    # noqa: E402

# 任务书写"6 个工具"：5 个业务工具 + 沙箱读写（save_file/read_file/list_dir）
EXPECTED_TOOLS = {"preprocess_doc", "search_knowledge", "freeze_source",
                  "list_sources", "archive_source",
                  "save_file", "read_file", "list_dir"}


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

    kb = KnowledgeBase(config.workspace, config.project_root,
                       config.project_path("COLLECTOR_SOURCES_DIR",
                                           "research-collector-agent/sources"))
    print("知识库目录 :")
    for label, path in (("staging", kb.staging_dir), ("frozen", kb.frozen_dir),
                        ("archive", kb.archive_dir)):
        count = len(list(path.glob("*.md"))) if path.is_dir() else 0
        print("  {0:<8}{1}（{2} 个 .md）".format(label + ":", path, count))
    records = kb.load_registry()
    print("  registry: {0}（{1} 条记录）".format(
        kb.registry_path, len(records)))
    if records:
        by_status = {}
        for record in records:
            by_status[record.get("status", "?")] = by_status.get(record.get("status", "?"), 0) + 1
        print("  状态分布: {0}".format(
            "，".join("{0}={1}".format(k, v) for k, v in sorted(by_status.items()))))

    if problems:
        print("\n[FAIL] 发现 {0} 个问题：".format(len(problems)))
        for item in problems:
            print("  - " + item)
        return 1
    print("\n[OK] 自检通过（未联网、未消耗额度）。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="成人睡眠监测调研 · 知识库 Agent")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--task", default=None)
    parser.add_argument("--ingest", action="store_true",
                        help="脚本模式：把采集 Agent 的来源卡全部预处理进 staging（不使用模型）")
    parser.add_argument("--freeze", default=None,
                        help="脚本模式：冻结指定 source_id（必须同时给 --by）")
    parser.add_argument("--archive", default=None,
                        help="脚本模式：归档指定 source_id")
    parser.add_argument("--by", default="", help="批准人姓名，--freeze 时必填")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    if args.check:
        return do_check()

    if args.freeze:
        config = Config()
        kb = KnowledgeBase(config.workspace, config.project_root,
                           config.project_path("COLLECTOR_SOURCES_DIR",
                                               "research-collector-agent/sources"))
        try:
            outcome = kb.freeze(args.freeze, args.by)
        except (PermissionError, ValueError, FileNotFoundError) as exc:
            print("拒绝冻结：{0}".format(exc))
            return 3
        record = outcome["record"]
        print("已冻结 {0}（approved_by={1}，v{2}）".format(
            record["source_id"], record["approved_by"], record["version"]))
        return 0

    if args.archive:
        config = Config()
        kb = KnowledgeBase(config.workspace, config.project_root,
                           config.project_path("COLLECTOR_SOURCES_DIR",
                                               "research-collector-agent/sources"))
        try:
            outcome = kb.archive(args.archive)
        except (PermissionError, ValueError, FileNotFoundError) as exc:
            print("拒绝归档：{0}".format(exc))
            return 3
        record = outcome["record"]
        print("已归档 {0}（v{1}）".format(record["source_id"], record["version"]))
        return 0

    if args.ingest:
        config = Config()
        kb = KnowledgeBase(config.workspace, config.project_root,
                           config.project_path("COLLECTOR_SOURCES_DIR",
                                               "research-collector-agent/sources"))
        sources_dir = config.project_path("COLLECTOR_SOURCES_DIR",
                                          "research-collector-agent/sources")
        files = sorted(sources_dir.glob("*.md")) if sources_dir.is_dir() else []
        if not files:
            print("来源卡目录为空：{0}".format(sources_dir))
            return 1

        added = skipped = failed = 0
        for path in files:
            try:
                outcome = kb.preprocess(str(path))
            except ValueError as exc:
                skipped += 1
                print("  [=] {0}：{1}".format(path.name, exc))
            except Exception as exc:                            # noqa: BLE001
                failed += 1
                print("  [!] {0}：{1}: {2}".format(path.name, type(exc).__name__, exc))
            else:
                added += 1
                record = outcome["record"]
                print("  [+] {0} {1}（{2} 级，staging）".format(
                    record["source_id"], record["title"][:40], record["evidence_level"]))
        print("入库 {0} 条，跳过 {1} 条，失败 {2} 条。".format(added, skipped, failed))
        return 0 if (added or skipped) and not failed else 1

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