from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from agent.config import Config                    # noqa: E402
from agent.draft import _clip, _snippet, draft_report     # noqa: E402

PUBMED_TEXT = """# Mandibular advancement device vs CPAP

- source_id: SRC001
- title: Mandibular advancement device vs CPAP

## 原文摘录（逐字，未改写）

1. Sleep Med. 2026 Nov 18;149:109361. doi: 10.1016/j.sleep.2026.109361. Online
ahead of print.
Mandibular advancement device vs continuous positive airway pressure in
obstructive sleep apnea: An updated systematic review and meta-analysis.
Murrieta Bruciaga LM(1), Liang AC(2), Castillo YC(3).
Author information:
(1)Universidad del Valle de Mexico, Hermosillo, Sonora, Mexico.
(2)Centro de Estudios Universitarios Xochicalco Campus Tijuana, Mexico.
Abstract
BACKGROUND: Mandibular advancement devices are an alternative to CPAP for
patients who cannot tolerate positive pressure therapy.
METHODS: Six databases were searched following PRISMA guidelines.
"""

CARD_TEXT = """# 澜猫睡眠X8产品手册

- source_id: SRC009
- title: 澜猫睡眠X8产品手册

## 关键观点

### 1. 三大核心功能（第3-4页）
- **脑电数据采集**：头贴无线传输至设备基座，手机App显示并实时上传云端
- **居家睡眠慢波增强**：实时睡眠分期和慢波监测，深度睡眠期间给予精准音源刺激
"""


class SnippetTests(unittest.TestCase):
    def test_pubmed_picks_background_not_citation(self):
        text = _snippet(PUBMED_TEXT)
        self.assertIn("Mandibular advancement devices", text)
        self.assertNotIn("doi:", text)
        self.assertNotIn("Universidad", text)          # 不能摘到作者单位

    def test_card_picks_key_point(self):
        text = _snippet(CARD_TEXT)
        self.assertIn("脑电数据采集", text)
        self.assertNotIn("source_id", text)

    def test_empty_text(self):
        self.assertEqual(_snippet(""), "")

    def test_short_continuation_line_is_not_dropped(self):
        """硬换行后的短行（outcomes.）是上一句的续行，不能当噪声丢掉。"""
        text = ("# T\n- source_id: SRC001\n\n## 原文摘录\n\n"
                "PURPOSE: This review aims to compare MAD and CPAP across several health\n"
                "outcomes.\n"
                "METHODS: see below.\n")
        snippet = _snippet(text)
        self.assertIn("health outcomes", snippet)
        self.assertNotIn("health METHODS", snippet)

    def test_clip_breaks_on_word_boundary(self):
        clipped = _clip("alpha beta gamma delta", 12)
        self.assertTrue(clipped.endswith("…"), clipped)
        self.assertEqual(clipped, "alpha beta…")
        self.assertEqual(_clip("short text", 40), "short text")


class DraftExclude(unittest.TestCase):
    """校验驳回后重写：被排除的来源不能再出现在报告里。"""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        kb = root / "knowledge-agent" / "knowledge_base"
        (kb / "frozen").mkdir(parents=True)
        (kb / "staging").mkdir(parents=True)
        (root / "research-collector-agent" / "sources").mkdir(parents=True)
        (root / "research-collector-agent" / "sources" / "SRC100.md").write_text(
            "- source_id: SRC100\n", encoding="utf-8")

        body = "睡眠监测设备可以记录心率与呼吸，并在长期使用中形成个人基线。\n"
        (kb / "frozen" / "SRC001.md").write_text(
            "# A\n- source_id: SRC001\n\n## 原文摘录\n" + body, encoding="utf-8")
        (kb / "staging" / "SRC002.md").write_text(
            "# B\n- source_id: SRC002\n\n## 原文摘录\n" + body, encoding="utf-8")
        (kb / "registry.jsonl").write_text("\n".join([
            json.dumps({"source_id": "SRC001", "title": "A", "evidence_level": "A",
                        "status": "frozen", "path": "frozen/SRC001.md"}, ensure_ascii=False),
            json.dumps({"source_id": "SRC002", "title": "B", "evidence_level": "C",
                        "status": "staging", "path": "staging/SRC002.md"}, ensure_ascii=False),
        ]), encoding="utf-8")

        self.config = Config(
            base_dir=root / "generator-agent",
            KB_FROZEN_DIR=str(kb / "frozen"),
            KB_REGISTRY=str(kb / "registry.jsonl"),
            COLLECTOR_SOURCES_DIR=str(root / "research-collector-agent" / "sources"),
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_exclude_drops_rejected_source(self):
        first = draft_report(self.config, "测试主题")
        self.assertTrue(first["ok"])
        self.assertIn("SRC002", first["markdown"])

        second = draft_report(self.config, "测试主题", exclude=["SRC002"])
        self.assertTrue(second["ok"])
        self.assertNotIn("SRC002", second["markdown"])
        self.assertIn("SRC001", second["markdown"])


class DraftDedupeAndRelevance(unittest.TestCase):
    """同一 URL 不能当两条证据；跑题来源不能进报告。"""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        kb = self.root / "knowledge-agent" / "knowledge_base"
        (kb / "frozen").mkdir(parents=True)
        (kb / "staging").mkdir(parents=True)
        (self.root / "research-collector-agent" / "sources").mkdir(parents=True)
        (self.root / "research-collector-agent" / "sources" / "SRC100.md").write_text(
            "- source_id: SRC100\n", encoding="utf-8")

        cpap = ("CPAP adherence remains a challenge; cardiovascular outcomes were "
                "compared in this systematic review of adherence and CPAP therapy.\n")
        bariatric = ("Sleep disturbances are common before metabolic bariatric surgery; "
                     "clinical outcomes will be assessed.\n")
        for sid, url, body in (
                ("SRC001", "https://pubmed.ncbi.nlm.nih.gov/43067176/", cpap),
                ("SRC003", "http://pubmed.ncbi.nlm.nih.gov/43067176", cpap),
                ("SRC005", "https://pubmed.ncbi.nlm.nih.gov/42999865/", bariatric)):
            (kb / "frozen" / (sid + ".md")).write_text(
                "# {0}\n- source_id: {0}\n\n## 原文摘录\n{1}".format(sid, body),
                encoding="utf-8")
        (kb / "registry.jsonl").write_text("\n".join([
            json.dumps({"source_id": sid, "title": sid, "evidence_level": "A",
                        "status": "frozen", "url_or_path": url,
                        "path": "frozen/{0}.md".format(sid)}, ensure_ascii=False)
            for sid, url, _ in (
                ("SRC001", "https://pubmed.ncbi.nlm.nih.gov/43067176/", cpap),
                ("SRC003", "http://pubmed.ncbi.nlm.nih.gov/43067176", cpap),
                ("SRC005", "https://pubmed.ncbi.nlm.nih.gov/42999865/", bariatric))
        ]), encoding="utf-8")
        self.config = Config(
            base_dir=self.root / "generator-agent",
            KB_FROZEN_DIR=str(kb / "frozen"),
            KB_REGISTRY=str(kb / "registry.jsonl"),
            COLLECTOR_SOURCES_DIR=str(self.root / "research-collector-agent" / "sources"),
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_same_url_deduplicated(self):
        outcome = draft_report(self.config, "CPAP adherence cardiovascular outcomes")
        self.assertTrue(outcome["ok"])
        self.assertIn("SRC001", outcome["markdown"])
        self.assertNotIn("SRC003", outcome["markdown"])
        self.assertEqual(outcome["duplicates_removed"], 1)
        self.assertIn("去重", outcome["markdown"])

    def test_off_topic_source_filtered(self):
        outcome = draft_report(self.config, "CPAP adherence cardiovascular outcomes")
        self.assertIn("SRC001", outcome["markdown"])
        self.assertNotIn("SRC005", outcome["markdown"])


if __name__ == "__main__":
    unittest.main()