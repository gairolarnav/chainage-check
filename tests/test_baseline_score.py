import sqlite3
import unittest
from contextlib import closing

from evaluation.score_baseline import AUDIT_TABLES, metrics, verify_replay


class BaselineScoreTests(unittest.TestCase):
    def test_unsupported_missing_and_abstained_are_distinct(self):
        def case(label, supported, prediction, emitted=0, correct=0):
            return dict(label=label, supported=supported, prediction=prediction,
                        emitted_locators=emitted, correct_locators=correct)

        result = metrics([case("discrepancy", False, None), case("pass", True, None),
                          case("unresolved", True, "unresolved", 1, 1),
                          case("pass", True, "discrepancy", 1, 0),
                          case("discrepancy", True, "discrepancy", 1, 1)])
        self.assertEqual((result["unsupported"], result["supported_without_prediction"]), (1, 1))
        for name, rate in [("coverage", 4/5), ("precision", 1/2), ("end_to_end_recall", 1/2),
                           ("abstention_among_supported", 1/4), ("locator_accuracy", 2/3)]:
            self.assertEqual(result[name]["rate"], rate)
        self.assertTrue(all(v["rate"] is None for v in metrics([]).values()
                            if isinstance(v, dict) and "rate" in v))

    def test_fail_closed_on_changed_inventory_empty_audit_or_heldout_evidence(self):
        freeze = {"families": {"f": {"file": "reserved.pdf", "sha256": "abc"}},
                  "development_revisions": {"dev.pdf": "def"}}
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE source_revision(path, sha256)")
            with self.assertRaisesRegex(ValueError, "inventory"):
                verify_replay(db, freeze)
            db.executemany("INSERT INTO source_revision VALUES(?,?)",
                           [("reserved.pdf", "abc"), ("dev.pdf", "def")])
            for table in AUDIT_TABLES:
                db.execute(f"CREATE TABLE {table}(record_json)")
                db.execute(f"INSERT INTO {table} VALUES('def')")
            verify_replay(db, freeze)
            db.execute("DELETE FROM tcs_rows")
            with self.assertRaisesRegex(ValueError, "empty"):
                verify_replay(db, freeze)
            db.execute("INSERT INTO tcs_rows VALUES('abc')")
            with self.assertRaisesRegex(ValueError, "case-level"):
                verify_replay(db, freeze)
