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
from agent.draft import _snippet, draft_report     # noqa: E402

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


if __name__ == "__main__":
    unittest.main()