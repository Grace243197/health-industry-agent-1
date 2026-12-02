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


class KeyFormat(unittest.TestCase):
    def test_key_shapes(self):
        self.assertTrue(ask_report._key_looks_usable("sk-" + "a1" * 16))
        self.assertTrue(ask_report._key_looks_usable("sk-sp-H.DYIHDL.MZ3V.signature"))
        self.assertTrue(ask_report._key_looks_usable("ollama"))
        self.assertFalse(ask_report._key_looks_usable("sk-short"))
        self.assertFalse(ask_report._key_looks_usable("key with spaces"))


class History(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.output = Path(self.temp.name)
        self.history = self.output / "history.jsonl"
        self.original = (ask_report.OUTPUT, ask_report.HISTORY, ask_report.AGENT_KB,
                         web_ui.OUTPUT, web_ui.HISTORY, web_ui.model_configured)
        ask_report.OUTPUT = self.output
        ask_report.HISTORY = self.history
        ask_report.AGENT_KB = self.output / "kb"
        web_ui.OUTPUT = self.output
        web_ui.HISTORY = self.history
        web_ui.model_configured = lambda: False

    def tearDown(self):
        (ask_report.OUTPUT, ask_report.HISTORY, ask_report.AGENT_KB,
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
        self.assertIn('name="model"', page)
        self.assertIn('name="mode"', page)
        filtered = web_ui.home(query="不存在").decode("utf-8")
        self.assertIn("没有匹配", filtered)

    def _write_kb(self, body: str):
        kb = ask_report.AGENT_KB
        (kb / "frozen").mkdir(parents=True)
        (kb / "frozen" / "SRC001.md").write_text(
            "# CPAP paper\n- source_id: SRC001\n- title: CPAP paper\n\n"
            "## 原文（逐字保留）\n\n## 原文摘录\n\nBACKGROUND: " + body + "\n",
            encoding="utf-8")
        (kb / "registry.jsonl").write_text(json.dumps({
            "source_id": "SRC001", "title": "CPAP paper", "status": "frozen",
            "evidence_level": "A", "path": "frozen/SRC001.md"}, ensure_ascii=False) + "\n",
            encoding="utf-8")

    def test_broad_terms_do_not_block(self):
        self._write_kb("CPAP adherence improves outcomes in adults with sleep apnea.")
        # “行业/市场/调研”是泛词，不该把 sleep 来源挡掉
        self.assertTrue(ask_report._agent_kb_evidence(["sleep", "industry"], 6))
        # 两个具体词都不在原文时，仍然拒绝
        self.assertEqual(
            ask_report._agent_kb_evidence(["cpap", "insomnia"], 6), [])

    def test_load_report_from_snapshot(self):
        (self.output / "20261201-120000_result.json").write_text(json.dumps({
            "question": "CPAP 依从性", "answer": "中文答案",
            "evidence": [{"source_id": "SRC001", "text_zh": "中文片段"}],
            "pipeline": False, "used_llm": False}, ensure_ascii=False), encoding="utf-8")
        data = web_ui.load_report("20261201-120000")
        self.assertTrue(data["from_history"])
        self.assertEqual(data["answer"], "中文答案")

    def test_load_report_from_legacy_markdown(self):
        (self.output / "20261201-120001_report.md").write_text(
            "# 旧问题\n\n## 一、结论\n\n中文结论\n\n## 二、证据清单\n\n"
            "| 序号 | 来源 | 等级 | 中文要点（机翻） |\n"
            "| --- | --- | --- | --- |\n"
            "| 1 | SRC001（旧标题） | A | 中文片段 |\n", encoding="utf-8")
        data = web_ui.load_report("20261201-120001")
        self.assertEqual(data["question"], "旧问题")
        self.assertEqual(data["evidence"][0]["text_zh"], "中文片段")

    def test_history_links_to_report_page(self):
        (self.output / "20261201-120002_report.md").write_text(
            "# 历史问题\n\n## 一、结论\n\n答案\n", encoding="utf-8")
        page = web_ui.home().decode("utf-8")
        self.assertIn('href="/report/20261201-120002"', page)

    def test_result_page_from_history(self):
        page = web_ui.result_page({
            "question": "历史问题", "answer": "中文答案", "evidence": [],
            "pipeline": False, "used_llm": False, "md_path": "", "pdf_path": "",
            "from_history": True}).decode("utf-8")
        self.assertIn("返回历史", page)
        self.assertIn("href=\"/#history\"", page)


if __name__ == "__main__":
    unittest.main()