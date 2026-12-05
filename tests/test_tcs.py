import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from nh753b.tcs import ScheduleRow, audit, parse_schedule, save_rows


def row(serial, start, end, length):
    return ScheduleRow(serial=serial, extent=dict(project="test", alignment="design",
        side="both", kind="interval", start_m=start, end_m=end, source=dict(
            file="test.pdf", sha256="a"*64, method="vector", read_quality="clear",
            field="row", raw_value="test", locator=dict(kind="pdf", page=1, detail=str(serial)))),
        length_m=length, tcs="TCS-1", description="test")


class CoverageTests(unittest.TestCase):
    def test_touching_intervals(self):
        result = audit([row(1, 0, 5, 5), row(2, 5, 10, 5)], 0, 10)
        self.assertEqual(result["covered_m"], 10)
        for key in ("gaps", "overlaps", "length_mismatches"):
            self.assertEqual(result[key], [])

    def test_nested_overlap_and_boundary_gaps(self):
        result = audit([row(1, 2, 10, 8), row(2, 4, 6, 3), row(3, 11, 12, 1)], 0, 13)
        self.assertEqual(result["covered_m"], 9)
        self.assertEqual([(g["start_m"], g["end_m"]) for g in result["gaps"]],
                         [(0, 2), (10, 11), (12, 13)])
        self.assertEqual(result["overlaps"], [dict(rows=[1, 2], start_m=4, end_m=6)])
        self.assertEqual(result["length_mismatches"], [dict(row=2, stated_m=3, measured_m=2)])

    def test_project_schedule(self):
        root = Path("reference material")
        pdf = root / "Typical Cross Sections/TCS Schedule NH-753B (02-09-2026).pdf"
        if not pdf.exists():
            self.skipTest("Local NH-753B sample unavailable")
        rows = parse_schedule(pdf, root)
        self.assertEqual([r.serial for r in rows], list(range(1, 127)))
        self.assertEqual([r.extent.source.locator.page for r in rows],
                         [1]*27 + [2]*31 + [3]*31 + [4]*31 + [5]*6)
        result = audit(rows)
        self.assertEqual((result["covered_m"], result["stated_total_m"]), (56230, 56230))
        for key in ("gaps", "overlaps", "length_mismatches", "outside_corridor"):
            self.assertEqual(result[key], [])
        with TemporaryDirectory() as folder:
            db = Path(folder, "test.sqlite")
            save_rows(db, rows)
            save_rows(db, rows)
            with sqlite3.connect(db) as conn:
                records = conn.execute("SELECT record_json FROM tcs_rows ORDER BY serial").fetchall()
            self.assertEqual([json.loads(record) for record, in records],
                             [r.model_dump(mode="json") for r in rows])
