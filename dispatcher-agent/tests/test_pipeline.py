from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from agent.config import Config                         # noqa: E402
from pipeline import (_count_verdicts, _first_staging_id, _harvest_payload,   # noqa: E402
                      _plan_rollback, _prepare_verification)


class PipelineHelpers(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "knowledge-agent" / "knowledge_base" / "frozen").mkdir(parents=True)
        (self.root / "knowledge-agent" / "knowledge_base" / "staging").mkdir(parents=True)
        (self.root / "verify-agent").mkdir(parents=True)
        self.config = Config(base_dir=self.root / "dispatcher-agent")

    def tearDown(self):
        self.temp.cleanup()

    def _write_registry(self, records):
        path = self.root / "knowledge-agent" / "knowledge_base" / "registry.jsonl"
        path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records),
                        encoding="utf-8")

    def test_first_staging_prefers_level_a(self):
        self._write_registry([
            {"source_id": "SRC001", "status": "staging", "evidence_level": "C"},
            {"source_id": "SRC002", "status": "staging", "evidence_level": "A"},
            {"source_id": "SRC003", "status": "frozen", "evidence_level": "A"},
        ])
        self.assertEqual(_first_staging_id(self.config), "SRC002")

    def test_first_staging_falls_back(self):
        self._write_registry([{"source_id": "SRC001", "status": "staging",
                               "evidence_level": "C"}])
        self.assertEqual(_first_staging_id(self.config), "SRC001")

    def test_no_staging(self):
        self._write_registry([{"source_id": "SRC001", "status": "frozen"}])
        self.assertEqual(_first_staging_id(self.config), "")

    def test_only_ids_ignores_stale_staging(self):
        """只看本轮新采集的编号，上一轮遗留的 staging 不能被冻结。"""
        self._write_registry([
            {"source_id": "SRC005", "status": "staging", "evidence_level": "A"},
            {"source_id": "SRC006", "status": "staging", "evidence_level": "C"},
        ])
        self.assertEqual(_first_staging_id(self.config, only_ids=["SRC006"]), "SRC006")
        self.assertEqual(_first_staging_id(self.config, only_ids=["SRC999"]), "")

    def test_harvest_payload_takes_last_json_line(self):
        stdout = "\n".join([
            "脚本模式采集：x",
            '{"cards": [{"source_id": "SRC001"}], "duplicates": []}',
            "共保存 1 份来源卡。",
        ])
        payload = _harvest_payload(stdout)
        self.assertEqual(payload["cards"][0]["source_id"], "SRC001")
        self.assertEqual(_harvest_payload("no json here"), {})

    def test_count_verdicts(self):
        results = [
            {"verdict": "verified", "source_ids": ["SRC001"]},
            {"verdict": "contradicted", "source_ids": ["SRC002"]},
            {"verdict": "insufficient", "source_ids": ["SRC003"]},
            {"verdict": "contradicted", "source_ids": ["SRC004"]},
        ]
        counts = _count_verdicts(results)
        self.assertEqual(counts["verified"], 1)
        self.assertEqual(counts["contradicted"], 2)
        self.assertEqual(counts["insufficient"], 1)

    def test_plan_rollback_only_contradicted(self):
        results = [
            {"verdict": "verified", "source_ids": ["SRC001"]},
            {"verdict": "contradicted", "source_ids": ["SRC002", "SRC003"]},
            {"verdict": "insufficient", "source_ids": ["SRC004"]},
        ]
        self.assertEqual(_plan_rollback(results), ["SRC002", "SRC003"])

    def test_plan_rollback_empty(self):
        self.assertEqual(_plan_rollback([]), [])
        self.assertEqual(_plan_rollback([{"verdict": "verified"}]), [])

    def test_prepare_verification_builds_claims_and_copies_sources(self):
        (self.root / "knowledge-agent" / "knowledge_base" / "frozen" / "SRC001.md").write_text(
            "x", encoding="utf-8")
        report = self.root / "report.md"
        report.write_text(
            "## 证据索引\n\n"
            "| # | 结论（claim） | source_id | 等级 | 原文位置 |\n"
            "| --- | --- | --- | --- | --- |\n"
            "| 1 | CPAP 是一线治疗 | SRC001 | A | frozen |\n"
            "| 2 | 设备可增强慢波 | SRC002 | C | staging |\n",
            encoding="utf-8")

        claims_dir, claim_count, copied = _prepare_verification(self.config, str(report))
        self.assertEqual(claim_count, 2)
        self.assertEqual(copied, 1)
        payload = json.loads((claims_dir / "claims_pipeline.json").read_text(encoding="utf-8"))
        self.assertEqual(payload[0]["source_id"], ["SRC001"])
        self.assertEqual(len(payload), 2)
        self.assertTrue((self.root / "verify-agent" / "sources" / "SRC001.md").is_file())


if __name__ == "__main__":
    unittest.main()