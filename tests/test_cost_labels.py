import json
import sqlite3
import unittest
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from nh753b.cost_labels import audit_cost_labels, reconcile


class CostLabels(unittest.TestCase):
    def test_reordered_operands_and_unsupported_formula(self):
        args = dict(label="Cost (A+i):", workbook_label="Cost (A+i):",
                    symbols={"C29":"A", "C30":"i"}, amounts={"A":Decimal(10), "i":Decimal(2)},
                    printed=Decimal(12))
        trace = reconcile(formula="=+C30+C29", **args)
        self.assertTrue(trace["dpr_label_matches_formula"])
        self.assertEqual(trace["printed_minus_label_rupees"], "0")
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            reconcile(formula="=C29*C30", **args)

    def test_actual_cost_labels_and_repeat_import(self):
        root = Path("reference material")
        if not root.exists():
            self.skipTest("Requires local DPR and R4 estimate")
        with TemporaryDirectory() as tmp:
            db = Path(tmp, "review.sqlite")
            result = audit_cost_labels(root, db)
            self.assertEqual(result, audit_cost_labels(root, db))
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual([json.loads(raw) for raw, in conn.execute("SELECT record_json FROM cost_label_checks")], [result])
        for key, number, difference, residual in [("C", 35, "1512768217", "0"), ("Total", 45, "-9917036089", "1")]:
            row = result[key]
            self.assertEqual(row["status"], "discrepancy")
            self.assertEqual(row["trace"]["printed_minus_label_rupees"], difference)
            self.assertEqual(row["trace"]["printed_minus_formula_rupees"], residual)
            refs = row["finding"]["evidence"]
            self.assertEqual(refs[0]["locator"]["page"], 52)
            self.assertEqual([r["locator"]["cells"] for r in refs[1:3]], [f"B{number}", f"C{number}"])
