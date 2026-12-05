import hashlib
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pydantic import ValidationError

from nh753b.inventory import ingest
from nh753b.models import Chainage, Evidence, Finding, share_alignment


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.source = Evidence(file="drawing.pdf", sha256="0" * 64,
            locator={"kind": "pdf", "page": 1, "detail": "row 1"},
            field="station", raw_value="1+000", method="vector", read_quality="clear")
        self.point = dict(project="demo", alignment="design", side="LHS", kind="point",
                          start_m=1000, source=self.source)

    def test_point_and_alignment(self):
        point = Chainage(**self.point)
        unknown = Chainage(**(self.point | {"alignment": "unknown"}))
        self.assertTrue(share_alignment(point, point))
        self.assertFalse(share_alignment(unknown, unknown))
        self.assertFalse(share_alignment(point, unknown))
        self.assertEqual(Chainage.model_validate_json(point.model_dump_json()), point)

    def test_interval(self):
        values = self.point | {"kind": "interval"}
        self.assertEqual(Chainage(**values, end_m=1001).end_m, 1001)
        for end in (None, 999, 1000):
            with self.subTest(end=end), self.assertRaises(ValidationError):
                Chainage(**values, end_m=end)

    def test_uncertain_evidence(self):
        other = self.source.model_copy(update={"raw_value": "1+005", "read_quality": "uncertain"})
        values = dict(id="test", rule="location", rule_version="1", module="location",
                      title="Station mismatch", comparison="1000 vs 1005 m",
                      suggested_action="Inspect drawing", evidence=[self.source, other])
        with self.assertRaisesRegex(ValidationError, "uncertain"):
            Finding(**values, status="discrepancy", severity="Major")
        self.assertEqual(Finding(**values, status="unresolved").review_state, "pending")
        values["evidence"][1] = other.model_copy(update={"read_quality": "verified"})
        self.assertEqual(Finding(**values, status="discrepancy", severity="Major").severity, "Major")


class InventoryTests(unittest.TestCase):
    def test_retry_revision_and_interruption(self):
        with TemporaryDirectory() as folder:
            root = Path(folder, "inputs")
            root.mkdir()
            db = Path(folder, "store.db")
            first = root / "drawing-R1.pdf"
            first.write_bytes(b"one")
            (root / ".hidden.xlsx").touch()
            self.assertEqual(ingest(root, db), {"scanned": 1, "added": 1, "total_revisions": 1})
            self.assertEqual(ingest(root, db)["added"], 0)
            first.write_bytes(b"two")

            def interrupted(_):
                yield first.resolve()
                raise KeyboardInterrupt()

            with patch("nh753b.inventory.source_files", interrupted), self.assertRaises(KeyboardInterrupt):
                ingest(root, db)
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute("SELECT sha256, revision FROM source_revision").fetchall(),
                                 [(hashlib.sha256(b"one").hexdigest(), "R1")])
            self.assertEqual(ingest(root, db)["total_revisions"], 2)
