import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from nh753b.schedules import AssetRow
from nh753b.shelters import audit_shelters, shelter_total


class ShelterTests(unittest.TestCase):
    def test_project_count_and_side_identity(self):
        root = Path("reference material")
        if not root.exists():
            self.skipTest("Requires local project documents")
        with TemporaryDirectory() as folder:
            db = Path(folder, "audit.sqlite")
            result = audit_shelters(root, db)
            self.assertEqual(result, audit_shelters(root, db))
            with closing(sqlite3.connect(db)) as conn:
                stored = conn.execute("SELECT record_json FROM shelter_count_checks").fetchall()
            self.assertEqual([json.loads(raw) for raw, in stored], [result])
        self.assertEqual((result["scheduled_shelters"], result["summary_shelters"], result["difference"]),
                         (21, 20, 1))
        self.assertEqual(result["finding"]["status"], "discrepancy")
        rows = [AssetRow.model_validate(r) for r in result["rows"]]
        pair = [r for r in rows if r.location.start_m == 130300]
        self.assertEqual([(r.evidence.locator.page, r.serial, r.location.side) for r in pair],
                         [(17, 9, "RHS"), (17, 10, "LHS")])
        self.assertEqual(result["summary"]["locator"]["page"], 58)
        self.assertEqual(shelter_total(rows[:-1]), 20)
        pair[1].location.side = "RHS"
        with self.assertRaisesRegex(ValueError, "Repeated chainage and side"):
            shelter_total(rows)
