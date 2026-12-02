from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
ROOT = TOOLS.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import web_ui   # noqa: E402


class FileWhitelist(unittest.TestCase):
    def test_valid_report_names(self):
        for name in ("20261130-120000_report.pdf", "20261130-120000_report.md"):
            self.assertIsNotNone(web_ui.FILE_PATTERN.match(name), name)

    def test_rejects_traversal_and_other_files(self):
        for name in ("../../.env", "report.pdf", "20261130-120000_report.txt",
                     "..%2F..%2F.env"):
            self.assertIsNone(web_ui.FILE_PATTERN.match(name), name)


class RegistryLoading(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "registry.jsonl"
        self.original = web_ui.KB_REGISTRY
        web_ui.KB_REGISTRY = self.path

    def tearDown(self):
        web_ui.KB_REGISTRY = self.original
        self.temp.cleanup()

    def test_missing_registry_is_empty(self):
        self.assertEqual(web_ui.load_kb_records(), [])

    def test_skips_broken_lines(self):
        self.path.write_text(
            '{"source_id": "SRC001", "status": "staging"}\n'
            '这不是 JSON\n'
            '\n'
            '{"source_id": "SRC002", "status": "frozen"}\n',
            encoding="utf-8")
        records = web_ui.load_kb_records()
        self.assertEqual([r["source_id"] for r in records], ["SRC001", "SRC002"])

    def test_staging_rows_have_freeze_form(self):
        self.path.write_text("\n".join([
            json.dumps({"source_id": "SRC001", "title": "A", "evidence_level": "C",
                        "status": "staging", "version": 1}, ensure_ascii=False),
            json.dumps({"source_id": "SRC002", "title": "B", "evidence_level": "A",
                        "status": "frozen", "version": 2}, ensure_ascii=False),
        ]), encoding="utf-8")
        page = web_ui.kb_page().decode("utf-8")
        self.assertIn("批准冻结", page)
        self.assertIn("name=\"approved_by\"", page)
        self.assertIn("归档", page)
        # frozen 条目不应再出现冻结表单
        self.assertEqual(page.count('name="approved_by"'), 1)


class Topics(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        (self.folder / "RD_demo.md").write_text(
            "# 传感器\n\n## 关键认识\n\n- 条目一\n- 条目二\n", encoding="utf-8")
        self.original = web_ui.KB_TOPICS
        web_ui.KB_TOPICS = self.folder

    def tearDown(self):
        web_ui.KB_TOPICS = self.original
        self.temp.cleanup()

    def test_topics_page_lists_topic(self):
        page = web_ui.topics_page().decode("utf-8")
        self.assertIn("传感器", page)
        self.assertIn("/kb/topic/RD_demo.md", page)

    def test_topic_page_renders_markdown(self):
        page = web_ui.topic_page("RD_demo.md").decode("utf-8")
        self.assertIn("<h1>传感器</h1>", page)
        self.assertIn("<li>条目一</li>", page)

    def test_topic_page_rejects_traversal(self):
        page = web_ui.topic_page("../../.env").decode("utf-8")
        self.assertIn("404", page)


if __name__ == "__main__":
    unittest.main()