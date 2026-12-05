"""Reconcile Schedule C's side-specific shelter quantities with the DPR summary."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

import pdfplumber

from .anchors import only_source
from .models import Finding
from .quantities import evidence
from .schedules import AssetRow, parse_document


def shelter_total(rows: list[AssetRow]) -> int:
    if not rows:
        raise ValueError("No shelter rows available")
    locations = set()
    total = 0
    for index, row in enumerate(rows, 1):
        location = row.location
        quantity = row.properties.get("shelters")
        if (row.category != "bus_shelter" or row.serial != index or row.unresolved
                or row.evidence.read_quality == "uncertain" or location is None
                or location.alignment != "design" or location.kind != "point"
                or location.side not in ("LHS", "RHS") or type(quantity) is not int or quantity < 1):
            raise ValueError(f"Review shelter row {row.serial} before counting")
        identity = (location.start_m, location.side)
        if identity in locations:
            raise ValueError(f"Repeated chainage and side at shelter row {row.serial}")
        locations.add(identity)
        total += quantity
    return total


def audit_shelters(root: Path, db: Path):
    if db.resolve().is_relative_to(root.resolve()):
        raise ValueError("Place the database outside the source directory")
    schedule = only_source(root, "Schedule C (*.pdf")
    rows = [r for r in parse_document(schedule, root, "C") if r.category == "bus_shelter"]
    report = only_source(root, "*Draft DPR*Main Report*R1.pdf")
    with report.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with pdfplumber.open(stream) as doc:
            text = doc.pages[57].extract_text() or ""
    summary = re.findall(r"^(Bus Bays/Shelters \(Nos\.\)\s*-\s*\d+ Bays?\s*/\s*(\d+) Shelters?)\s*$",
                         text, re.M | re.I)
    if len(summary) != 1 or not rows:
        raise ValueError("Cannot identify shelter count operands")
    raw, count = summary[0]
    refs = [r.evidence for r in rows] + [
        evidence(report, root, digest, 58, "Bus Bays/Shelters (Nos.), proposed", raw, "shelters")]
    reported = int(count)
    try:
        scheduled = shelter_total(rows)
    except ValueError as error:
        scheduled, status, comparison = None, "unresolved", str(error)
    else:
        status = "pass" if scheduled == reported else "discrepancy"
        comparison = f"Schedule C §6.1 lists {scheduled} shelters; the DPR summary lists {reported}."
    finding = None
    if status != "pass":
        key = f"shelter-count-v1:{refs[0].sha256}:{digest}:C6.1:DPR58"
        finding = Finding(id=hashlib.sha256(key.encode()).hexdigest(), rule="bus-shelter-count",
            rule_version="1", module="totals_and_citations", status=status,
            severity="Major" if status == "discrepancy" else None,
            title="Reconcile proposed bus shelter count", comparison=comparison, evidence=refs,
            suggested_action="Check each chainage and side against the approved plan and reconcile the schedule, summary and estimate.")
    result = dict(status=status, scheduled_shelters=scheduled, summary_shelters=reported,
                  difference=None if scheduled is None else scheduled-reported,
                  rows=[r.model_dump() for r in rows], summary=refs[-1].model_dump(),
                  finding=finding.model_dump() if finding else None)
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS shelter_count_checks (
            schedule_hash TEXT, report_hash TEXT, record_json TEXT NOT NULL,
            PRIMARY KEY(schedule_hash, report_hash))""")
        conn.execute("INSERT OR REPLACE INTO shelter_count_checks VALUES (?,?,?)",
                     (refs[0].sha256, digest, json.dumps(result)))
    return result
