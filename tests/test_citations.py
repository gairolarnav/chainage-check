import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from nh753b.citations import audit_citations, compare_manuals, identifier, iso_date, manual
from nh753b.models import Evidence


class ScheduleDCitations(unittest.TestCase):
    def test_equivalent_and_ambiguous_manuals(self):
        def read(text):
            return manual(Evidence(file="D.pdf", sha256="0"*64, field="manual", raw_value=text,
                                   method="vector", read_quality="clear",
                                   locator=dict(kind="pdf", page=1, detail="manual clause")))
        a = read("IRC: SP: 84 - 2019")
        self.assertIsNone(compare_manuals([a, read("irc:sp:84–2019")]))
        self.assertEqual(compare_manuals([a, read("IRC:SP:??")]).status, "unresolved")
        self.assertEqual(identifier("Efile No. RT-\n25035/07/2023–RS(Part) (221534)"),
                         "RT-25035/07/2023-RS(PART)")
        self.assertEqual(iso_date("24th December, 2024"), iso_date("24.12.2024"))

    def test_actual_register_and_repeat_import(self):
        root = Path("reference material")
        if not root.exists():
            self.skipTest("Requires local Schedule D")
        with TemporaryDirectory() as tmp:
            db = Path(tmp, "review.sqlite")
            result = audit_citations(root, db)
            self.assertEqual(result, audit_citations(root, db))
            with closing(sqlite3.connect(db)) as conn:
                stored = conn.execute("SELECT record_json FROM schedule_d_citations").fetchall()
            self.assertEqual([json.loads(raw) for raw, in stored], [result])
        self.assertEqual(result["finding"]["severity"], "Major")
        self.assertEqual([(e["locator"]["page"], e["locator"]["detail"]) for e in result["finding"]["evidence"]],
                         [(1, "§2(a)"), (2, "Annexure I §1, opening paragraph"), (2, "Annexure I §1(a)")])
        citations = result["citations"]
        self.assertEqual(len(citations), 27)
        self.assertEqual([(c["issuer"], c["number"], c["edition"]) for c in citations[:3]],
                         [("IRC", "SP:73", "2018"), ("IRC", "SP:84", "2019"), ("IRC", "SP:84", "2019")])
        same = [c for c in citations if c["number"] == "RT-25035/07/2023-RS(PART)"]
        self.assertEqual([(c["issuer"], c["date"]) for c in same], [("MoRTH", "2024-12-24")]*2)
        self.assertIsNone(next(c for c in citations if c["number"] == "12.40/2025")["issuer"])
