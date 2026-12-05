"""Verify the evaluation freeze separately from the rules being measured."""
import hashlib
import tomllib
import unittest
from collections import Counter
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdfium
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "evaluation/holdout-v1.toml"
FROZEN_HASH = "fe45f5c18f66d3072cecaf0820d718339b2b7dea07a72efa242b88bba6d777d7"


class HoldoutTests(unittest.TestCase):
    def setUp(self):
        self.freeze = tomllib.loads(MANIFEST.read_text())

    def test_frozen_partition_and_labels(self):
        self.assertEqual(hashlib.sha256(MANIFEST.read_bytes()).hexdigest(), FROZEN_HASH)
        families = self.freeze["families"]
        development = self.freeze["development_revisions"]
        self.assertEqual(len(development), 12)
        self.assertEqual(len({f["file"] for f in families.values()}), 3)
        for family in families.values():
            self.assertNotIn(family["file"], development)
            self.assertNotIn(family["sha256"], development.values())
        cases = self.freeze["cases"]
        self.assertEqual(len({c["id"] for c in cases}), len(cases))
        self.assertEqual({c["family"] for c in cases}, set(families))
        for name in families:
            counts = Counter(c["label"] for c in cases if c["family"] == name)
            self.assertEqual(counts, {"pass": 1, "discrepancy": 1, "unresolved": 1})

    def test_source_revisions_and_case_locators(self):
        root = ROOT / "reference material"
        if not root.is_dir():
            self.skipTest("Requires local source inventory")
        for name, family in self.freeze["families"].items():
            source = root / family["file"]
            with source.open("rb") as stream:
                self.assertEqual(hashlib.file_digest(stream, "sha256").hexdigest(), family["sha256"])
            workbook = source.suffix == ".xlsx"
            reader = load_workbook(source, read_only=True, data_only=True) if workbook else pdfium.PdfDocument(source)
            with closing(reader):
                for case in self.freeze["cases"]:
                    if case["family"] != name:
                        continue
                    for locator in case["evidence"]:
                        with self.subTest(case=case["id"], locator=locator):
                            if workbook:
                                sheet = reader[locator["sheet"]]
                                for cell, expected in locator["cells"].items():
                                    self.assertEqual(sheet[cell].value, expected, cell)
                            else:
                                self.assertGreaterEqual(locator["page"], 1)
                                with closing(reader[locator["page"] - 1]) as page, closing(page.get_textpage()) as text:
                                    printed = " ".join(text.get_text_range().split())
                                    for anchor in locator["anchors"]:
                                        self.assertIn(anchor, printed)
