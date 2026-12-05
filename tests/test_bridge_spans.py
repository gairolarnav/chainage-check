import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from nh753b.bridge_spans import Observation, audit_bridge, compare, drawing_read, span
from nh753b.models import Evidence, Finding


class BridgeSpanTests(unittest.TestCase):
    def reference(self):
        return Evidence(file="drawing.pdf", sha256="a"*64, field="proposed bridge spans",
                        raw_value="No uniquely readable existing/proposed span pair", unit="m",
                        method="vector", read_quality="clear",
                        locator=dict(kind="pdf", page=1, detail="bridge detail"))

    def test_comparison_uses_arrangement_and_requires_clear_evidence(self):
        design = Observation(evidence=self.reference(), proposed=span(1, "36"))
        other = Observation(evidence=self.reference(), proposed=span(1, "36.00"))
        self.assertIsNone(compare([design, other]))
        other.proposed = span(3, "12")
        self.assertEqual(compare([design, other]).status, "discrepancy")
        other.evidence.read_quality = "uncertain"
        self.assertEqual(compare([design, other]).status, "unresolved")

    def test_incomplete_span_pair_cannot_borrow_the_next_callout(self):
        text = ("STRUCTURE DETAIL EXISTING PROPOSED CHAINAGE "
                "129+650 127+505 MNB MNB DISMANTLE RE-CONS. 3X12 M "
                "STRUCTURE DETAIL EXISTING PROPOSED 1X36 M")
        self.assertIsNone(drawing_read(text, self.reference()).proposed)

    def test_project_sources_and_repeat_import(self):
        root = Path("reference material")
        if not root.exists():
            self.skipTest("Requires local NH-753B sample")
        with TemporaryDirectory() as tmp:
            database = Path(tmp, "review.sqlite")
            result = audit_bridge(root, database)
            self.assertEqual(audit_bridge(root, database), result)
            with closing(sqlite3.connect(database)) as conn:
                stored = conn.execute("SELECT record_json FROM bridge_span_checks").fetchall()
            self.assertEqual([json.loads(raw) for raw, in stored], [result])
        finding = Finding.model_validate_json(json.dumps(result["finding"]))
        self.assertEqual((finding.status, finding.severity, finding.location.start_m),
                         ("discrepancy", "Major", 127505))
        schedule, main, service, furniture, boq = result["observations"]
        self.assertIn("row 5", schedule["evidence"]["locator"]["detail"])
        self.assertEqual(schedule["evidence"]["locator"]["page"], 40)
        for item, page in [(main, 13), (service, 67), (furniture, 13)]:
            self.assertEqual(item["evidence"]["locator"]["page"], page)
            self.assertEqual(item["existing"]["count"], 3)
            self.assertEqual(float(item["existing"]["metres"]), 12)
            self.assertEqual(item["proposed"]["count"], 1)
            self.assertEqual(float(item["proposed"]["metres"]), 36)
        self.assertEqual(boq["evidence"]["locator"], dict(kind="xlsx", sheet="Bridge", cells="E8:G8"))
        self.assertEqual(boq["proposed"], dict(count=3, metres="12"))
