"""Reconcile Schedule B slip-road row 20 with the published quantities."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pdfplumber

from .anchors import only_source
from .models import Evidence, Finding, Record
from .schedules import station


class SlipRoad(Record):
    serial: int
    start_m: int
    end_m: int
    lhs_m: int | None
    rhs_m: int | None
    total_m: int


def reconcile(rows: list[SlipRoad], total: int, summary_km: Decimal):
    if [row.serial for row in rows] != list(range(1, 21)):
        raise ValueError("Unresolved slip-road table: expected printed rows 1–20")
    row = rows[-1]
    if row.lhs_m is not None or row.rhs_m is None or row.end_m <= row.start_m:
        raise ValueError("Review row 20 chainages and side allocation")
    span = row.end_m - row.start_m
    printed_sum = sum(item.total_m for item in rows)
    corrected = printed_sum - row.total_m + row.rhs_m
    return dict(endpoint_length_m=span, rhs_m=row.rhs_m, printed_row_m=row.total_m,
                row_delta_m=row.total_m-row.rhs_m, other_rows_m=printed_sum-row.total_m,
                printed_rows_sum_m=printed_sum, printed_total_m=total,
                row20_adjusted_sum_m=corrected, dpr_summary_km=str(summary_km),
                summary_matches_printed_total=summary_km*1000 == total,
                rollup_confirmed=span == row.rhs_m and printed_sum == total)


def evidence(path, root, digest, page, detail, raw, unit):
    return Evidence(file=path.relative_to(root).as_posix(), sha256=digest,
                    locator=dict(kind="pdf", page=page, detail=detail), field=detail,
                    raw_value=raw, unit=unit, method="vector", read_quality="clear")


def audit_slip_roads(root: Path, db: Path):
    if db.resolve().is_relative_to(root.resolve()):
        raise ValueError("Place the database outside the source directory")
    schedule = only_source(root, "Schedule B (*.pdf")
    report = only_source(root, "*Draft DPR*Main Report*R1.pdf")
    with schedule.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with pdfplumber.open(stream) as doc:
            tables = [t for t in doc.pages[7].extract_tables()
                      if t[-1][0] == "Total (m)" and t[1].count("RHS") == 1]
            if len(tables) != 1:
                raise ValueError("Cannot identify the unique slip-road table on Schedule B page 8")
            table = tables[0]
    rows = []
    for cells in table[2:-1]:
        serial, start, end, lhs, rhs, width, total, *remarks = [v for v in cells if v is not None]
        rows.append(SlipRoad(serial=int(serial), start_m=station(start), end_m=station(end),
                             lhs_m=None if lhs == "-" else int(lhs), rhs_m=None if rhs == "-" else int(rhs),
                             total_m=int(total)))
    total = int(table[-1][-2])
    with report.open("rb") as stream:
        report_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with pdfplumber.open(stream) as doc:
            matches = re.findall(r"^Slip Roads \(km\)\s+-\s+(\d+(?:\.\d+)?)\s*$",
                                 doc.pages[57].extract_text(), re.M | re.I)
    if len(matches) != 1:
        raise ValueError("Cannot resolve the proposed slip-road length on DPR page 58")
    trace = reconcile(rows, total, Decimal(matches[0]))
    section = "§2.8.4(a), slip roads"
    refs = [
        evidence(schedule, root, digest, 8, section + ", row 20, chainages and side lengths",
                 " | ".join(v for v in table[-2][1:11] if v is not None), "km chainage; m side lengths"),
        evidence(schedule, root, digest, 8, section + ", row 20, total", str(rows[-1].total_m), "m"),
        evidence(schedule, root, digest, 8, section + ", rows 1–20, Total column",
                 ", ".join(str(r.total_m) for r in rows), "m"),
        evidence(schedule, root, digest, 8, section + ", Total (m) footer", str(total), "m"),
        evidence(report, root, report_hash, 58, "Slip Roads (km), proposed", matches[0], "km"),
    ]
    finding = None
    if trace["row_delta_m"] or not trace["rollup_confirmed"] or not trace["summary_matches_printed_total"]:
        finding = Finding(id=hashlib.sha256(f"slip-roads-v1:{digest}:{report_hash}:20".encode()).hexdigest(),
            rule="slip-road-row20-rollup", rule_version="1", module="totals_and_citations",
            status="discrepancy", severity="Major", title="Slip-road quantity reconciliation",
            evidence=refs, comparison=(f"Endpoint difference {trace['endpoint_length_m']} m; RHS "
                f"{trace['rhs_m']} m; row total {rows[-1].total_m} m. Printed rows sum to "
                f"{trace['printed_rows_sum_m']} m; footer {total} m; DPR summary {matches[0]} km. "
                f"Substituting the RHS length in row 20 gives {trace['row20_adjusted_sum_m']} m."),
            suggested_action="Verify the approved RHS lay-by limits, then reconcile row 20, the schedule total and DPR summary.")
    result = dict(trace=trace, rows=[r.model_dump() for r in rows],
                  evidence=[e.model_dump() for e in refs], finding=finding.model_dump() if finding else None)
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS slip_road_checks (
            schedule_hash TEXT, report_hash TEXT, record_json TEXT NOT NULL,
            PRIMARY KEY(schedule_hash, report_hash))""")
        conn.execute("INSERT OR REPLACE INTO slip_road_checks VALUES (?,?,?)",
                     (digest, report_hash, json.dumps(result)))
    return result
