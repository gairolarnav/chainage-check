import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from nh753b.models import Chainage, contains_point
from nh753b.schedules import AssetRow, import_schedules
from nh753b.tcs import END, parse_schedule


def point_at(station, *, side="unspecified", alignment="design", project="NH-753B"):
    return Chainage(
        project=project, alignment=alignment, side=side, kind="point", start_m=station,
        source=dict(file="lookup.pdf", sha256="a" * 64, method="vector", read_quality="clear",
                    field="chainage", raw_value=str(station),
                    locator=dict(kind="pdf", page=1, detail="point query")),
    )


class PointLookupTests(unittest.TestCase):
    def test_boundary_needs_declared_corridor_end(self):
        start = point_at(100)
        interval = Chainage(**(start.model_dump() | {"kind": "interval", "end_m": 120}))
        for station, expected in [(99, False), (100, True), (119, True), (120, False)]:
            with self.subTest(station=station):
                self.assertEqual(contains_point(interval, point_at(station), corridor_end_m=150), expected)
        self.assertTrue(contains_point(interval, point_at(120), corridor_end_m=120))
        self.assertFalse(contains_point(interval, point_at(121), corridor_end_m=120))

    def test_side_and_alignment_are_part_of_a_point_lookup(self):
        left = point_at(100, side="LHS")
        right = point_at(100, side="RHS")
        self.assertTrue(contains_point(left, left, corridor_end_m=200))
        self.assertFalse(contains_point(left, right, corridor_end_m=200))
        self.assertTrue(contains_point(point_at(100, side="both"), right, corridor_end_m=200))
        self.assertFalse(contains_point(point_at(100), right, corridor_end_m=200))
        for other in [point_at(100, alignment="existing"), point_at(100, alignment="unknown"),
                      point_at(100, project="different"), point_at(101)]:
            self.assertFalse(contains_point(left, other, corridor_end_m=200))


class ProjectLocationTests(unittest.TestCase):
    def test_all_shared_tcs_boundaries_and_final_endpoint(self):
        root = Path("reference material")
        pdf = root / "Typical Cross Sections/TCS Schedule NH-753B (02-09-2026).pdf"
        if not pdf.exists():
            self.skipTest("Requires local TCS schedule")
        rows = parse_schedule(pdf, root)

        def matches(station):
            point = point_at(station)
            return [r.serial for r in rows if contains_point(r.extent, point, corridor_end_m=END)]

        self.assertEqual(len(rows), 126)
        for left, right in zip(rows, rows[1:]):
            boundary = right.extent.start_m
            with self.subTest(boundary=boundary):
                self.assertEqual(left.extent.end_m, boundary)
                self.assertEqual(matches(boundary - 1), [left.serial])
                self.assertEqual(matches(boundary), [right.serial])
        self.assertEqual(matches(172900), [126])
        self.assertEqual(matches(172901), [])

    def test_import_preserves_sides_and_accepts_selective_gaps(self):
        root = Path("reference material")
        if not root.is_dir():
            self.skipTest("Requires local schedules")
        with TemporaryDirectory() as folder:
            database = Path(folder, "review.sqlite")
            report = import_schedules(root, database)
            with closing(sqlite3.connect(database)) as conn:
                records = [AssetRow.model_validate_json(raw) for raw, in
                           conn.execute("SELECT record_json FROM schedule_assets")]
        self.assertEqual(report["unresolved_records"], 0)
        shelters = [r for r in records if r.category == "bus_shelter"]
        for side, expected in [("LHS", [10]), ("RHS", [9]), ("unspecified", [9, 10])]:
            query = point_at(130300, side=side)
            hits = [r.serial for r in shelters if contains_point(r.location, query, corridor_end_m=END)]
            self.assertCountEqual(hits, expected)

        for category, expected_count, expected_gaps in [
            ("plantation", 69, 40), ("speed_deviation", 14, 13)
        ]:
            with self.subTest(category=category):
                rows = sorted((r for r in records if r.category == category),
                              key=lambda r: r.location.start_m)
                self.assertEqual(len(rows), expected_count)
                gaps = [(a.location.end_m, b.location.start_m) for a, b in zip(rows, rows[1:])
                        if a.location.end_m < b.location.start_m]
                self.assertEqual(len(gaps), expected_gaps)
                self.assertFalse(any(r.unresolved for r in rows))
                for start, end in gaps:
                    query = point_at((start + end) // 2)
                    self.assertFalse(any(contains_point(r.location, query, corridor_end_m=END)
                                         for r in rows))
