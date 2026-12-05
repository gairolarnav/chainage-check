import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from nh753b import drawing_tables, drawings
from nh753b.models import Evidence, Finding


class UncertainOperandTests(unittest.TestCase):
    def evidence(self, raw, quality="clear"):
        return Evidence(file="drawing.pdf", sha256="a" * 64, method="vector",
                        locator=dict(kind="pdf", page=2, detail="width"),
                        field="width", raw_value=raw, read_quality=quality)

    def test_equal_and_unequal_uncertain_widths_have_no_verdict(self):
        for value in ["20", "21", "?"]:
            sheet = dict(dimensions={"road": self.evidence("20"),
                                     "overall width": self.evidence(value, "uncertain")},
                         components=["road"], read_issues={"width": [], "rows": [], "total": []},
                         locations=[], total=None)
            result = drawings.check_sheet(sheet, [])
            self.assertIsNone(result["width_agrees"])
            self.assertIsNone(result["calculated_width_mm"])

    def test_uncertain_row_blocks_both_grid_checks(self):
        sheet = dict(dimensions={}, components=[], read_issues={"width": [], "rows": [], "total": []},
                     locations=[dict(start_m=1, end_m=3, length_m=2,
                                     evidence=self.evidence("1 3 2", "uncertain"))],
                     total=self.evidence("2"))
        result = drawings.check_sheet(sheet, [])
        self.assertIsNone(result["location_rows_agree"])
        self.assertIsNone(result["location_total_agrees"])

    def test_uncertain_height_cannot_pass_or_report_a_discrepancy(self):
        for criterion in ["<3m", "≤3m", "?"]:
            finding = drawings.compare_title("TCS-1", self.evidence("<3m"),
                                             self.evidence(criterion, "uncertain"))
            self.assertEqual(finding.status, "unresolved")
            self.assertIsNone(finding.severity)


class ReviewPersistenceTests(unittest.TestCase):
    def test_unreadable_dimensions_and_ambiguous_grid_row_survive_retry(self):
        root = Path("reference material")
        if not root.exists():
            self.skipTest("Requires local drawing and schedule samples")
        actual_dimensions = drawings.read_dimensions
        actual_cell = drawing_tables.read_cell

        def missing_band(labels, cite, code):
            if code == "TCS-2":
                # Remove just one reference label from the real drawing to break the hierarchy.
                labels = list(labels)
                labels.pop(next(i for i, (text, _) in enumerate(labels) if text == "VARIES"))
            return actual_dimensions(labels, cite, code)

        def ambiguous_cell(cell, templates, bold=None):
            value = actual_cell(cell, templates, bold)
            if value == "117+240":
                raise ValueError("Ambiguous last digit")
            return value

        with TemporaryDirectory() as folder:
            db = Path(folder, "review.sqlite")
            # A retry of the same source must replace the previous clear verdict.
            drawings.import_drawings(root, db)
            with patch.object(drawings, "read_dimensions", missing_band), patch.object(
                    drawing_tables, "read_cell", ambiguous_cell):
                result = drawings.import_drawings(root, db, Path(folder, "previews"))
                with closing(sqlite3.connect(db)) as conn:
                    records = dict(conn.execute("SELECT code, record_json FROM tcs_drawings"))
                self.assertEqual(result, drawings.import_drawings(root, db))
                with closing(sqlite3.connect(db)) as conn:
                    self.assertEqual(records, dict(conn.execute("SELECT code, record_json FROM tcs_drawings")))
        self.assertEqual(set(records), {"TCS-1", "TCS-2"})
        first, second = (json.loads(records[k]) for k in ("TCS-1", "TCS-2"))
        self.assertIsNone(first["checks"]["location_rows_agree"])
        self.assertIsNone(first["checks"]["location_total_agrees"])
        self.assertTrue(first["checks"]["width_agrees"])
        self.assertEqual(len(first["locations"]), 36)
        self.assertIsNone(second["checks"]["width_agrees"])
        self.assertIsNone(second["checks"]["calculated_width_mm"])
        self.assertTrue(second["checks"]["location_rows_agree"])
        self.assertTrue(second["checks"]["location_total_agrees"])
        for sheet, page, field in [(first, 2, "panel 1, grid row position 1"), (second, 3, "dimension stack")]:
            review, = [f for f in sheet["findings"] if f["status"] == "unresolved"]
            finding = Finding.model_validate_json(json.dumps(review))
            self.assertEqual(finding.review_state, "pending")
            self.assertIsNone(finding.severity)
            evidence, = finding.evidence
            self.assertEqual(evidence.field, field)
            self.assertEqual(evidence.read_quality, "uncertain")
            self.assertEqual(evidence.locator.page, page)
            self.assertIsNotNone(evidence.locator.bbox)
            self.assertTrue(finding.suggested_action)
