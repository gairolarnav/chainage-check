import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from nh753b.anchors import extract_pairs, import_anchors


class AnchorTests(unittest.TestCase):
    def test_ticks_and_unlabelled_pairs(self):
        for text in ["129+650 127+505 MNB MNB", "STRUCTURE DETAIL EXISTING PROPOSED CHAINAGE 150+240 150+260"]:
            self.assertEqual(list(extract_pairs(text)), [])

    def test_exact_asset_matches(self):
        root = Path("reference material")
        if not root.exists():
            self.skipTest("Requires local drawing PDFs")
        with TemporaryDirectory() as folder:
            db = Path(folder, "review.sqlite")
            summary = import_anchors(root, db)
            self.assertEqual(summary, import_anchors(root, db))
            self.assertEqual(summary["matched"], 20)
            self.assertCountEqual(summary["unresolved"], [150240, 162840])
            with sqlite3.connect(db) as conn:
                rows = [json.loads(row) for row, in conn.execute("SELECT record_json FROM bridge_anchors")]
            self.assertEqual(len(rows), 22)
            bridge = next(r for r in rows if r["existing"]["start_m"] == 129650)
            self.assertEqual(bridge["design_m"], 127505)
            self.assertEqual(len({p["source"]["file"] for p in bridge["drawing_points"]}), 2)
            for r in rows:
                self.assertEqual(r["design_m"] is None, r["status"] == "unresolved")
