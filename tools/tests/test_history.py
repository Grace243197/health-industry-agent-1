from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import ask_report          # noqa: E402
import web_ui              # noqa: E402
from zh_terms import expand_terms, to_english_query   # noqa: E402


class ChineseQuery(unittest.TestCase):
    def test_maps_common_terms(self):
        self.assertEqual(to_english_query("CPAP 依从性与心血管结局"),
                         "CPAP adherence cardiovascular outcomes")
        self.assertEqual(to_english_query("成人睡眠呼吸暂停"),
                         "adult sleep apnea")

    def test_keeps_english_query(self):
        self.assertEqual(to_english_query("CPAP adherence outcomes"),
                         "CPAP adherence outcomes")

    def test_unknown_chinese_is_left_alone(self):
        self.assertEqual(to_english_query("完全不懂的词"), "完全不懂的词")

    def test_expand_terms_longest_first(self):
        terms = expand_terms("阻塞性睡眠呼吸暂停与睡眠监测")
        self.assertIn("obstructive sleep apnea", terms)
        self.assertIn("sleep monitoring", terms)
        self.assertLess(terms.index("obstructive sleep apnea"),
                        terms.index("sleep monitoring"))


class History(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.output = Path(self.temp.name)
        self.history = self.output / "history.jsonl"
        self.original = (ask_report.OUTPUT, ask_report.HISTORY,
                         web_ui.OUTPUT, web_ui.HISTORY, web_ui.model_configured)
        ask_report.OUTPUT = self.output
        ask_report.HISTORY = self.history
        web_ui.OUTPUT = self.output
        web_ui.HISTORY = self.history
        web_ui.model_configured = lambda: False

    def tearDown(self):
        (ask_report.OUTPUT, ask_report.HISTORY,
         web_ui.OUTPUT, web_ui.HISTORY, web_ui.model_configured) = self.original
        self.temp.cleanup()

    def test_append_and_load(self):
        ask_report._append_history(
            "CPAP 依从性与心血管结局", "pipeline", [{"source_id": "SRC001"}],
            "20261201-120000_report.md", "", False, "CPAP adherence cardiovascular outcomes")
        records = web_ui.load_history()
        self.assertEqual(records[0]["question"], "CPAP 依从性与心血管结局")
        self.assertEqual(records[0]["source_ids"], ["SRC001"])
        self.assertEqual(records[0]["mode"], "pipeline")

    def test_legacy_report_backfilled(self):
        (self.output / "20261130-120000_report.md").write_text(
            "# 旧报告里的问题\n\n正文\n", encoding="utf-8")
        records = web_ui.load_history()
        self.assertEqual(records[0]["question"], "旧报告里的问题")
        self.assertTrue(records[0]["legacy"])

    def test_search_filters_question(self):
        ask_report._append_history("CPAP 依从性", "local", [])
        ask_report._append_history("失眠的可穿戴监测", "local", [])
        records = web_ui.load_history()
        matched = web_ui.search_history(records, "CPAP")
        self.assertEqual([r["question"] for r in matched], ["CPAP 依从性"])

    def test_home_has_search_and_history(self):
        ask_report._append_history("CPAP 依从性", "local", [])
        page = web_ui.home().decode("utf-8")
        self.assertIn("历史提问", page)
        self.assertIn('name="q"', page)
        filtered = web_ui.home(query="不存在").decode("utf-8")
        self.assertIn("没有匹配", filtered)


if __name__ == "__main__":
    unittest.main()