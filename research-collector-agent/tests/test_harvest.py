from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from agent.harvest import (_looks_corporate, _next_id, known_urls,   # noqa: E402
                           normalize_url)


class HarvestHelpers(unittest.TestCase):
    def test_next_id_continues_sequence(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "SRC001.md").write_text("x", encoding="utf-8")
            (folder / "SRC007.md").write_text("x", encoding="utf-8")
            self.assertEqual(_next_id(folder), "SRC008")

    def test_next_id_from_empty(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(_next_id(Path(temp)), "SRC001")

    def test_corporate_hints(self):
        self.assertTrue(_looks_corporate("产品手册", "https://example.com"))
        self.assertTrue(_looks_corporate("新品发布", "https://example.com"))
        self.assertFalse(_looks_corporate(
            "Sleep staging validation", "https://pubmed.ncbi.nlm.nih.gov/1/"))

    def test_normalize_url_merges_pmid_variants(self):
        for url in ("https://pubmed.ncbi.nlm.nih.gov/43067176/",
                    "http://pubmed.ncbi.nlm.nih.gov/43067176",
                    "https://europepmc.org/article/MED/43067176"):
            self.assertEqual(normalize_url(url), "pmid:43067176")

    def test_known_urls_reads_cards(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "SRC001.md").write_text(
                "- source_id: SRC001\n- url_or_path: https://pubmed.ncbi.nlm.nih.gov/1/\n",
                encoding="utf-8")
            (folder / "SRC002.md").write_text(
                "- source_id: SRC002\n- url_or_path: https://pubmed.ncbi.nlm.nih.gov/2\n",
                encoding="utf-8")
            known = known_urls(folder)
            self.assertEqual(known["pmid:1"], "SRC001")
            self.assertEqual(known["pmid:2"], "SRC002")


if __name__ == "__main__":
    unittest.main()