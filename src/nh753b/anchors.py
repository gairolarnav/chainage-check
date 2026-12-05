"""Resolve exact Schedule A bridge locations from labelled structure-detail callouts."""
import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import pypdfium2 as pdf

from .models import Chainage, Evidence
from .schedules import parse_document, station

PAIR = re.compile(r"(?<![\d+])(\d{3}\+\d{3}) (\d{3}\+\d{3}) (MNB|MJB) \3\b")
CATEGORIES = {"MNB": "minor_bridge", "MJB": "major_bridge"}


def only_source(root, pattern):
    files = list(root.rglob(pattern))
    if len(files) != 1:
        raise ValueError(f"Expected one source matching {pattern}; found {len(files)}")
    return files[0]


def extract_pairs(text):
    if "STRUCTURE DETAIL" in text and "EXISTING PROPOSED" in text and "CHAINAGE" in text:
        yield from PAIR.finditer(text)


def import_anchors(root: Path, db: Path):
    if db.resolve().is_relative_to(root.resolve()):
        raise ValueError("Place the database outside the source directory")
    assets = parse_document(only_source(root, "Schedule A (*.pdf"), root, "A")
    candidates = defaultdict(list)
    revisions = []
    for pattern in ("*Plan & Profile.pdf", "*Furniture Drawing.pdf"):
        path = only_source(root, pattern)
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            revisions.append(digest)
            stream.seek(0)
            with pdf.PdfDocument(stream) as doc:
                for page_number, page in enumerate(doc, 1):
                    text = " ".join(page.get_textpage().get_text_bounded().split())
                    for match in extract_pairs(text):
                        existing, proposed, code = match.groups()
                        evidence = Evidence(file=path.relative_to(root).as_posix(), sha256=digest,
                            locator=dict(kind="pdf", page=page_number,
                                         detail=f"Structure detail {code}, existing {existing}, proposed {proposed}"),
                            field="existing and proposed bridge chainages", raw_value=match.group(),
                            method="vector", read_quality="clear")
                        candidates[CATEGORIES[code], station(existing)].append(Chainage(
                            project="NH-753B", alignment="design", side="unspecified", kind="point",
                            start_m=station(proposed), source=evidence))
    records = []
    for asset in assets:
        if asset.category not in CATEGORIES.values():
            continue
        points = candidates.get((asset.category, asset.location.start_m), []) if asset.location else []
        values = {p.start_m for p in points}
        status = "matched" if len(values) == 1 else "unresolved"
        reason = None if status == "matched" else (
            "Conflicting drawing chainages" if values else "No exact labelled bridge pair")
        records.append(dict(category=asset.category, serial=asset.serial, status=status, reason=reason,
            existing=asset.location.model_dump() if asset.location else None,
            schedule_evidence=asset.evidence.model_dump(), design_m=next(iter(values)) if status == "matched" else None,
            drawing_points=[point.model_dump() for point in points]))
    run = hashlib.sha256("|".join([assets[0].evidence.sha256, *revisions]).encode()).hexdigest()
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS bridge_anchors (
            revision_set TEXT, category TEXT, serial INTEGER, record_json TEXT NOT NULL,
            PRIMARY KEY(revision_set, category, serial))""")
        conn.execute("DELETE FROM bridge_anchors WHERE revision_set=?", (run,))
        conn.executemany("INSERT INTO bridge_anchors VALUES (?, ?, ?, ?)",
            ((run, r["category"], r["serial"], json.dumps(r)) for r in records))
    return {"bridges": len(records), "matched": sum(r["status"] == "matched" for r in records),
            "unresolved": [r["existing"]["start_m"] if r["existing"] else None for r in records
                           if r["status"] == "unresolved"]}
