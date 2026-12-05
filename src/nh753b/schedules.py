"""Import the selected tables of the NH-753B A, C and D schedule set."""
import hashlib
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

import pdfplumber

from .models import Chainage, Evidence, Record


# Page range, identifying first-header text, number of header rows.
TABLES = {
    "A": [("major_bridge", (6,), "River", 2),
          ("minor_bridge", (7,), "Deck Width", 1),
          ("culvert", (8, 9, 10), "Culvert Type", 2)],
    "C": [("bus_shelter", (17, 18), "From Side Nos.", 1),
          ("plantation", (21, 22, 23), "Nos. of Trees", 2)],
    "D": [("speed_deviation", (11,), "Speed (kmph)", 2)],
}


class AssetRow(Record):
    category: str
    serial: int | None
    evidence: Evidence
    location: Chainage | None = None
    properties: dict[str, str | int]
    unresolved: list[str]


def station(value: str) -> int:
    if not re.fullmatch(r"\d+\+\d{3}", value):
        raise ValueError(f"Invalid chainage {value!r}")
    return int(value.replace("+", ""))


def decode(category, cells):
    side = "unspecified"
    first = cells[1]
    last = None
    issues = []
    if category == "major_bridge":
        _, river, first, foundation, sub, superstructure, spans, width = cells
        props = dict(river=river, foundation=foundation, substructure=sub,
                     superstructure=superstructure, spans_m=spans, deck_width_m=width)
    elif category == "minor_bridge":
        _, first, subtype, extra, spans, width = cells
        props = dict(subtype=extra or subtype, spans_m=spans, deck_width_m=width)
        if extra or not subtype:
            issues.append("Verify merged subtype or side-specific deck-width cells")
    elif category == "culvert":
        _, first, subtype, count, opening, remarks = cells
        props = dict(subtype=subtype, spans=int(count), opening_m=opening, remarks=remarks)
    elif category == "bus_shelter":
        _, first, side, count, remarks = cells
        props = dict(shelters=int(count), remarks=remarks)
    else:
        _, first, last, length, quantity = [cell for cell in cells if cell]
        props = dict(length_m=int(length))
        if category == "plantation":
            props["trees"] = int(quantity)
        else:
            speed, unit = quantity.split()
            if unit != "km/h":
                raise ValueError(f"Unknown speed unit {unit}")
            props["speed_kmh"] = int(speed)
        if station(last) - station(first) != int(length):
            issues.append("Stated length differs from the chainage interval")
    return first, last, side, props, issues


def apply_bridge_cells(table, page_records):
    """Resolve only text enclosed by the printed merged cell at each row."""
    geometry = table.rows[1:]
    for i, (row, geom) in enumerate(zip(page_records, geometry, strict=True)):
        if row.serial is None:
            continue
        middle = (geom.cells[0][1] + geom.cells[0][3]) / 2
        for owner, group in zip(page_records, geometry):
            cell = group.cells[2]
            if cell and cell[1] <= middle < cell[3]:
                raw = json.loads(owner.evidence.raw_value)
                if raw[2] == "Box Type" and row.properties.get("subtype") == "":
                    row.properties["subtype"] = raw[2]
                    row.unresolved.remove("Verify merged subtype or side-specific deck-width cells")
                    row.evidence.locator.detail += f"; subtype cell begins at printed row {owner.serial}"
                break
        raw = json.loads(row.evidence.raw_value)
        if raw[2:4] == ["LHS\nRHS", "RCC"] and i + 1 < len(geometry):
            following = page_records[i + 1]
            bottom = geometry[i + 1].cells[-1]
            upper = geom.cells[-1]
            if (following.serial is None and bottom and upper and
                    abs(bottom[1] - upper[3]) < 0.1 and abs(bottom[3] - geom.cells[0][3]) < 0.1):
                lower_raw = json.loads(following.evidence.raw_value)
                row.properties["deck_width_lhs_m"] = row.properties.pop("deck_width_m")
                row.properties["deck_width_rhs_m"] = lower_raw[-1]
                row.evidence.raw_value = json.dumps([raw, lower_raw], ensure_ascii=False)
                row.evidence.locator.detail += "; including RHS continuation"
                row.unresolved.remove("Verify merged subtype or side-specific deck-width cells")
                following.properties["included_in_printed_row"] = row.serial
    return [r for r in page_records if "included_in_printed_row" not in r.properties]


def parse_document(path, root, schedule):
    filename = path.relative_to(root).as_posix()
    records = []
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with pdfplumber.open(stream) as pdf:
            for category, pages, signature, header_count in TABLES[schedule]:
                expected = 1
                for page in pages:
                    page_start = len(records)
                    tables = pdf.pages[page-1].find_tables()
                    matches = [t for t in tables if signature in
                               " ".join(" ".join(c or "" for c in t.extract()[0]).split())]
                    if len(matches) != 1:
                        raise ValueError(f"{filename} page {page}: cannot identify {category} table")
                    for position, raw in enumerate(matches[0].extract()[header_count:], header_count + 1):
                        cells = [" ".join((c or "").split()) for c in raw]
                        if cells[0].startswith("Total"):
                            continue
                        serial = int(cells[0]) if cells[0].isdigit() else None
                        detail = f"{category}, table row {position}"
                        if serial is not None:
                            detail += f", printed row {serial}"
                        evidence = Evidence(file=filename, sha256=digest, field=category,
                            locator=dict(kind="pdf", page=page, detail=detail),
                            raw_value=json.dumps(raw, ensure_ascii=False), method="vector",
                            read_quality="clear")
                        location, props, issues = None, {}, []
                        try:
                            first, last, side, props, issues = decode(category, cells)
                            location = Chainage(project="NH-753B",
                                alignment="existing" if schedule == "A" else "design",
                                kind="interval" if last else "point", side=side,
                                start_m=station(first), end_m=station(last) if last else None,
                                source=evidence)
                        except (ValueError, IndexError) as error:
                            issues.append(str(error))
                        if serial != expected:
                            issues.append(f"Expected printed serial {expected}; verify row or continuation")
                        if serial is not None:
                            expected = serial + 1
                        records.append(AssetRow(category=category, serial=serial, evidence=evidence,
                            location=location, properties=props, unresolved=issues))
                    if category == "minor_bridge":
                        records[page_start:] = apply_bridge_cells(matches[0], records[page_start:])
    return records


def import_schedules(root: Path, db: Path):
    if db.resolve().is_relative_to(root.resolve()):
        raise ValueError("Place the database outside the source directory")
    records = []
    for schedule in TABLES:
        paths = list(root.rglob(f"Schedule {schedule} (*.pdf"))
        if len(paths) != 1:
            raise ValueError(f"Expected one Schedule {schedule} PDF; found {len(paths)}")
        records.extend(parse_document(paths[0], root, schedule))
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS schedule_assets (
            file TEXT, sha256 TEXT, page INTEGER, locator TEXT, record_json TEXT NOT NULL,
            PRIMARY KEY(file, sha256, page, locator))""")
        for file, digest in {(r.evidence.file, r.evidence.sha256) for r in records}:
            conn.execute("DELETE FROM schedule_assets WHERE file=? AND sha256=?", (file, digest))
        conn.executemany("INSERT INTO schedule_assets VALUES (?, ?, ?, ?, ?)",
            ((r.evidence.file, r.evidence.sha256, r.evidence.locator.page,
              r.evidence.locator.detail, r.model_dump_json()) for r in records))
    return {"numbered_rows": dict(Counter(r.category for r in records if r.serial is not None)),
            "stored_records": len(records), "unresolved_records": sum(bool(r.unresolved) for r in records)}
