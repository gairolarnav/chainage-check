import hashlib
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from streamlit.testing.v1 import AppTest

from nh753b.bridge_spans import audit_bridge
from nh753b.models import Evidence
from nh753b.reviewer import ReviewItem, connect, history, parse_search, source_preview


def render_review(database, root):
    from contextlib import closing
    from pathlib import Path
    from nh753b.app import screen
    from nh753b.reviewer import connect

    with closing(connect(Path(database))) as db:
        screen(db, Path(root))


class ReviewerTests(unittest.TestCase):
    def test_chainage_and_interval_limits(self):
        self.assertEqual(parse_search(" 127+505 "), parse_search("127505"))
        with self.assertRaises(ValueError):
            parse_search("127+50")
        item = ReviewItem(None, [("design", 100, 200), ("design", 172800, 172900)])
        for metres in (100, 199, 172900):
            self.assertTrue(item.matches("design", metres))
        self.assertFalse(item.matches("design", 200))
        self.assertFalse(item.matches("existing", 100))

    def test_refuse_changed_and_outside_sources(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "test.pdf").write_bytes(b"changed")
            ref = Evidence(file="test.pdf", sha256=hashlib.sha256(b"original").hexdigest(),
                           field="title", raw_value="example", method="vector", read_quality="clear",
                           locator=dict(kind="pdf", page=1, detail="title"))
            with self.assertRaisesRegex(ValueError, "revision"):
                source_preview(root, ref)
            with self.assertRaisesRegex(ValueError, "outside"):
                source_preview(root, ref.model_copy(update={"file": "../outside.pdf"}))

    def test_review_bridge_and_reopen_after_reimport(self):
        root = Path("reference material").resolve()
        if not root.is_dir():
            self.skipTest("Requires local NH-753B sample")
        with TemporaryDirectory() as tmp:
            path = Path(tmp, "review.sqlite")
            original = audit_bridge(root, path)
            args = (str(path), str(root))
            app = AppTest.from_function(render_review, args=args, default_timeout=30).run()
            self.assertFalse(app.exception)
            app.text_input[0].set_value("127+505").run()
            self.assertIn("127+505", app.header[0].value)
            self.assertTrue(any("Major" in c.value for c in app.caption))
            self.assertFalse(app.warning)
            self.assertIn("E8", str(app.table[0].value))
            app.button[0].click().run()
            self.assertTrue(app.warning)
            disposition = next(s for s in app.selectbox if s.label == "Disposition")
            disposition.select("Request clarification")
            app.text_area[0].set_value("Confirm approved GAD.")
            app.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertTrue(app.success)
            app.radio[0].set_value("existing").run()
            self.assertFalse(app.header)
            app.text_input[0].set_value("129+650").run()
            self.assertTrue(app.header)
            self.assertEqual(audit_bridge(root, path), original)
            reopened = AppTest.from_function(render_review, args=args, default_timeout=30).run()
            self.assertIn("Confirm approved GAD.", str(reopened.table[-1].value))
            with closing(connect(path)) as db:
                rows = history(db, original["finding"]["id"])
                self.assertEqual(len(rows), 1)
                self.assertTrue(rows[0][2].endswith("Z"))
