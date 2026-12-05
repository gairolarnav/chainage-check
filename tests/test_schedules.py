import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from nh753b.schedules import decode, import_schedules, station


class ScheduleTests(unittest.TestCase):
    def test_station_and_length_review(self):
        with self.assertRaisesRegex(ValueError, "Invalid chainage"):
            station("123+4")
        fields = ["1", "100+000", "100+200", "200", "80 km/h"]
        self.assertEqual(decode("speed_deviation", fields)[-1], [])
        fields[3] = "199"
        self.assertTrue(decode("speed_deviation", fields)[-1])

    def test_local_sources(self):
        root = Path("reference material")
        if not root.exists():
            self.skipTest("Requires local schedule PDFs")
        with TemporaryDirectory() as folder:
            db = Path(folder, "review.sqlite")
            report = import_schedules(root, db)
            self.assertEqual(report, import_schedules(root, db))
            self.assertEqual(report["numbered_rows"], dict(major_bridge=1, minor_bridge=21,
                culvert=92, bus_shelter=21, plantation=69, speed_deviation=14))
            with sqlite3.connect(db) as conn:
                rows = [json.loads(value) for value, in conn.execute("SELECT record_json FROM schedule_assets")]
            self.assertEqual(len(rows), 218)
            self.assertEqual(report["unresolved_records"], 0)
            bridges = {r["serial"]: r for r in rows if r["category"] == "minor_bridge"}
            for serial in [*range(1, 5), *range(6, 12), 13, *range(15, 22)]:
                self.assertEqual(bridges[serial]["properties"]["subtype"], "Box Type")
            split = bridges[14]["properties"]
            self.assertEqual((split["subtype"], split["deck_width_lhs_m"], split["deck_width_rhs_m"]),
                             ("RCC", "7.50", "8.20"))
            for r in rows:
                locator = r["evidence"]["locator"]
                self.assertGreater(locator["page"], 0)
                if r["serial"] is not None:
                    self.assertIn(f"printed row {r['serial']}", locator["detail"])
                else:
                    self.assertTrue(r["unresolved"])
                    self.assertEqual(locator["page"], 7)
            shelters = [r["location"]["side"] for r in rows if r["category"] == "bus_shelter"
                        and r["location"]["start_m"] == 130300]
            self.assertCountEqual(shelters, ["LHS", "RHS"])
            self.assertTrue(all(r["location"]["alignment"] == "existing" for r in rows
                                if r["category"] == "culvert"))
            self.assertEqual(sum(r["properties"]["length_m"] for r in rows
                                 if r["category"] == "speed_deviation"),
                             sum(r["location"]["end_m"] - r["location"]["start_m"] for r in rows
                                 if r["category"] == "speed_deviation"))
