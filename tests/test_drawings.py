import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from nh753b.drawing_tables import grid
from nh753b.drawings import check_sheet, height_condition, import_drawings
from nh753b.models import Evidence, Finding


class DrawingChecks(unittest.TestCase):
    def test_height_comparison_preserves_equality(self):
        self.assertNotEqual(height_condition("height <3.0M"), height_condition("height ≤ 3 m"))
        self.assertEqual(height_condition("height <=3.00m"), height_condition("height ≤ 3 m"))
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            height_condition("height ?3m")

    def test_unreadable_grid(self):
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            grid(Image.new("L", (100, 100), color=255))

    def test_project_sheets(self):
        root = Path("reference material")
        if not root.exists():
            self.skipTest("Requires local drawing and TCS schedule")
        with TemporaryDirectory() as folder:
            db = Path(folder, "review.sqlite")
            previews = Path(folder, "previews")
            result = import_drawings(root, db, previews)
            self.assertEqual(import_drawings(root, db), result)
            with closing(sqlite3.connect(db)) as conn:
                sheets = dict(conn.execute("SELECT code, record_json FROM tcs_drawings"))
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM tcs_drawings").fetchone()[0], 2)
            for index, count, width, length in [(1, 37, 20610, 19325), (2, 16, 22610, 5880)]:
                code = f"TCS-{index}"
                data = json.loads(sheets[code])
                self.assertEqual(result[code]["calculated_width_mm"], width)
                for key in ["width_agrees", "location_rows_agree", "location_total_agrees"]:
                    self.assertTrue(result[code][key])
                self.assertEqual([r["serial"] for r in data["locations"]], list(range(1, count+1)))
                self.assertEqual(int(data["total"]["raw_value"]), length)
                refs = [data["title"], data["total"], *data["dimensions"].values(),
                        *(r["evidence"] for r in data["locations"])]
                for ref in refs:
                    evidence = Evidence.model_validate_json(json.dumps(ref))
                    self.assertEqual(evidence.locator.page, index+1)
                    self.assertIsNotNone(evidence.locator.bbox)
                self.assertTrue((previews / f"{code}.png").is_file())
            first = json.loads(sheets["TCS-1"])
            finding, = first["findings"]
            item = Finding.model_validate_json(json.dumps(finding))
            self.assertEqual(item.status, "discrepancy")
            self.assertEqual([e.locator.page for e in item.evidence], [2, 1])
            self.assertTrue(all(e.locator.bbox for e in item.evidence))
            self.assertTrue((previews / "TCS-1-schedule-row-1.png").is_file())
            self.assertFalse(json.loads(sheets["TCS-2"])["findings"])

            # Alter the displayed width alone: arithmetic must now disagree.
            for key, raw in first["dimensions"].items():
                first["dimensions"][key] = Evidence.model_validate_json(json.dumps(raw))
            first["total"] = Evidence.model_validate_json(json.dumps(first["total"]))
            for row in first["locations"]:
                row["evidence"] = Evidence.model_validate_json(json.dumps(row["evidence"]))
            first["dimensions"]["overall width"].raw_value = "20611"
            self.assertFalse(check_sheet(first, [])["width_agrees"])
