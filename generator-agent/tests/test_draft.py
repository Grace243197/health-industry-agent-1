from __future__ import annotations

import sys
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from agent.draft import _snippet   # noqa: E402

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


if __name__ == "__main__":
    unittest.main()