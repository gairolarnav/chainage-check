"""Read the NH-753B design-chainage schedule and check its declared corridor."""
import hashlib
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pdfplumber

from .models import Chainage, Evidence, Record

ROW = re.compile(r"(\d+) (\d+\+\d{3}) (\d+\+\d{3}) (\d+) (TCS-\d+[A-Z]?) (.+)")
START, END = 116670, 172900


class ScheduleRow(Record):
    serial: int
    extent: Chainage
    length_m: int
    tcs: str
    description: str


def parse_schedule(path: Path, root: Path) -> list[ScheduleRow]:
    filename = path.resolve().relative_to(root.resolve()).as_posix()
    rows = []
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with pdfplumber.open(stream) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                if page.page_number == 1:
                    header, marker, text = text.partition("From To\n")
                    if not marker or "TCS Schedule" not in header:
                        raise ValueError("Unrecognized TCS schedule header")
                if not text.strip():
                    raise ValueError(f"Unreadable schedule page {page.page_number}")
                for line in text.splitlines():
                    match = ROW.fullmatch(line.strip())
                    if not match:
                        raise ValueError(f"Unrecognized schedule row on page {page.page_number}: {line}")
                    number, start, end, length, code, description = match.groups()
                    if int(number) != len(rows) + 1:
                        raise ValueError(f"Unexpected serial {number} on page {page.page_number}")
                    evidence = Evidence(file=filename, sha256=digest, method="vector",
                        read_quality="clear", field="TCS schedule row", raw_value=line,
                        locator={"kind": "pdf", "page": page.page_number, "detail": f"Row {number}"})
                    extent = Chainage(project="NH-753B", alignment="design", side="unspecified",
                        kind="interval", start_m=int(start.replace("+", "")),
                        end_m=int(end.replace("+", "")), source=evidence)
                    rows.append(ScheduleRow(serial=int(number), extent=extent,
                        length_m=int(length), tcs=code, description=description))
    if not rows:
        raise ValueError("Schedule contains no rows")
    return rows


def audit(rows: list[ScheduleRow], start: int = START, end: int = END) -> dict:
    """Measure the union within the expected corridor, retaining issue locations."""
    frontier = start
    owner = None
    gaps, overlaps, mismatches, outside = [], [], [], []
    for row in sorted(rows, key=lambda r: (r.extent.start_m, r.serial)):
        left, right = row.extent.start_m, row.extent.end_m
        if right - left != row.length_m:
            mismatches.append(dict(row=row.serial, stated_m=row.length_m, measured_m=right-left))
        if left < start or right > end:
            outside.append(row.serial)
        left, right = max(left, start), min(right, end)
        if right <= left:
            continue
        if left > frontier:
            gaps.append(dict(start_m=frontier, end_m=left, before_row=row.serial))
        elif left < frontier:
            overlaps.append(dict(start_m=left, end_m=min(right, frontier),
                                 rows=[owner, row.serial]))
        if right > frontier:
            frontier, owner = right, row.serial
    if frontier < end:
        gaps.append(dict(start_m=frontier, end_m=end, before_row=None))
    return dict(rows=len(rows), expected_start_m=start, expected_end_m=end,
                covered_m=end-start-sum(g["end_m"]-g["start_m"] for g in gaps),
                stated_total_m=sum(r.length_m for r in rows), gaps=gaps, overlaps=overlaps,
                length_mismatches=mismatches, outside_corridor=outside)


def save_rows(db: Path, rows: list[ScheduleRow]) -> None:
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS tcs_rows (
            file TEXT, sha256 TEXT, serial INTEGER, record_json TEXT NOT NULL,
            PRIMARY KEY(file, sha256, serial))""")
        conn.executemany("""INSERT INTO tcs_rows VALUES (?, ?, ?, ?)
            ON CONFLICT(file, sha256, serial) DO UPDATE SET record_json=excluded.record_json""",
            ((r.extent.source.file, r.extent.source.sha256, r.serial, r.model_dump_json())
             for r in rows))
