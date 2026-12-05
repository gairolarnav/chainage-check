"""Read saved audits and keep an independent history of officer decisions."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

import pypdfium2 as pdfium
from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries

from .models import Excel, Finding
from .tcs import END

TABLES = ("tcs_drawings", "bridge_span_checks", "slip_road_checks", "shelter_count_checks",
          "cost_label_checks", "schedule_d_citations")
DECISIONS = ("Confirm observation", "Request clarification", "Dismiss observation", "Reopen")
PDF_LOCK = Lock()


@dataclass
class ReviewItem:
    finding: Finding
    # Alignment, start, optional exclusive end (inclusive at the corridor terminus)
    extents: list[tuple[str, int, int | None]]

    def matches(self, alignment, metres):
        for axis, start, end in self.extents:
            if axis != alignment:
                continue
            if end is None and metres == start:
                return True
            if end is not None and (start <= metres < end or metres == end == END):
                return True
        return False


def parse_search(text):
    if not re.fullmatch(r"[0-9]{1,6}(?:\+[0-9]{3})?", text.strip()):
        raise ValueError("Enter chainage as 127+505 or 127505 metres.")
    return int(text.strip().replace("+", ""))


def review_items(db):
    items = []
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in TABLES:
        if table not in tables:
            continue
        for raw, in db.execute(f"SELECT record_json FROM {table}"):
            record = json.loads(raw)
            if table == "cost_label_checks":
                findings = [v.get("finding") for v in record.values()]
            elif table == "tcs_drawings":
                findings = record["findings"]
            else:
                findings = [record.get("finding")]
            for data in filter(None, findings):
                f = Finding.model_validate_json(json.dumps(data))
                extents = []
                if f.location:
                    extents.append((f.location.alignment, f.location.start_m, f.location.end_m))
                if table == "bridge_span_checks":
                    extents.append(("existing", record["existing_m"], None))
                elif table == "slip_road_checks":
                    extents.extend(("design", r["start_m"], r["end_m"])
                                   for r in record["rows"] if r["serial"] == 20)
                elif table == "shelter_count_checks":
                    for row in record["rows"]:
                        loc = row["location"]
                        if not loc:
                            continue
                        extents.append((loc["alignment"], loc["start_m"], loc["end_m"]))
                elif table == "tcs_drawings" and f.rule == "embankment-height":
                    extents.extend(("design", r["start_m"], r["end_m"]) for r in record["locations"]
                                   if r["evidence"]["read_quality"] != "uncertain")
                items.append(ReviewItem(f, extents))
    return sorted(items, key=lambda item: (item.finding.title, item.finding.id))


def connect(path: Path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)
    db.execute("""CREATE TABLE IF NOT EXISTS officer_decisions (
        seq INTEGER PRIMARY KEY, finding_id TEXT NOT NULL, disposition TEXT NOT NULL,
        reason TEXT NOT NULL, decided_at TEXT NOT NULL DEFAULT
        (strftime('%Y-%m-%dT%H:%M:%fZ','now')))""")
    return db


def save_decision(db, finding_id, disposition, reason):
    if disposition not in DECISIONS or not reason.strip():
        raise ValueError("Select a disposition and enter your reasoning.")
    with db:
        db.execute("INSERT INTO officer_decisions(finding_id, disposition, reason) VALUES(?,?,?)",
                   (finding_id, disposition, reason.strip()))


def history(db, finding_id):
    return db.execute("""SELECT disposition, reason, decided_at FROM officer_decisions
                         WHERE finding_id=? ORDER BY seq DESC""", (finding_id,)).fetchall()


def source_preview(root, ref):
    path = (root / ref.file).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Source is outside the reference directory.")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != ref.sha256:
            raise ValueError("The available file differs from the cited revision.")
        stream.seek(0)
        loc = ref.locator
        if isinstance(loc, Excel):
            with closing(load_workbook(stream, read_only=True, data_only=False)) as book:
                sheet = book[loc.sheet]
                left, top, right, bottom = range_boundaries(loc.cells)
                return [{"Cell": cell.coordinate, "Contents": str(cell.value)}
                        for row in sheet.iter_rows(min_row=top, max_row=bottom,
                                                   min_col=left, max_col=right)
                        for cell in row if cell.value is not None]
        with PDF_LOCK, closing(pdfium.PdfDocument(stream)) as document:
            with closing(document[loc.page - 1]) as page:
                image = page.render(scale=2).to_pil().convert("RGB")
                if loc.bbox:
                    x0, y0, x1, y1 = loc.bbox
                    image = image.crop((int(x0 * image.width), int(y0 * image.height),
                                        int(x1 * image.width + 0.999), int(y1 * image.height + 0.999)))
                return image
