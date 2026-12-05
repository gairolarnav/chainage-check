import json
import sqlite3
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from nh753b.quantities import SlipRoad, audit_slip_roads, reconcile


class SlipRoadChecks(unittest.TestCase):
    def test_consistent_quantities_and_missing_row(self):
        rows = [SlipRoad(serial=i, start_m=i*10, end_m=i*10+10, lhs_m=None, rhs_m=10, total_m=10)
                for i in range(1, 21)]
        trace = reconcile(rows, 200, Decimal("0.2"))
        self.assertTrue(trace["rollup_confirmed"])
        self.assertTrue(trace["summary_matches_printed_total"])
        self.assertEqual(trace["row_delta_m"], 0)
        with self.assertRaisesRegex(ValueError, "expected printed rows"):
            reconcile(rows[1:], 200, Decimal("0.2"))

    def test_project_trace_and_retry(self):
        root = Path("reference material")
        if not root.exists():
            self.skipTest("Requires local project documents")
        with TemporaryDirectory() as folder:
            db = Path(folder, "review.sqlite")
            result = audit_slip_roads(root, db)
            self.assertEqual(audit_slip_roads(root, db), result)
            with closing(sqlite3.connect(db)) as conn:
                stored = conn.execute("SELECT record_json FROM slip_road_checks").fetchall()
            self.assertEqual([json.loads(raw) for raw, in stored], [result])
        trace = result["trace"]
        self.assertEqual((trace["endpoint_length_m"], trace["rhs_m"], trace["printed_row_m"]), (400, 400, 450))
        self.assertEqual((trace["other_rows_m"], trace["printed_total_m"], trace["row20_adjusted_sum_m"]),
                         (23390, 23840, 23790))
        self.assertTrue(trace["rollup_confirmed"])
        self.assertTrue(trace["summary_matches_printed_total"])
        self.assertEqual(result["finding"]["status"], "discrepancy")
        self.assertEqual([r["locator"]["page"] for r in result["evidence"]], [8, 8, 8, 8, 58])
