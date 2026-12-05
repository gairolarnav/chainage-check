"""Compare the proposed span arrangement of the reconstructed bridge at design Ch. 127+505."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pdfplumber
import pypdfium2 as pdf
from openpyxl import load_workbook

from .anchors import extract_pairs, only_source
from .models import Chainage, Evidence, Finding, Record

EXISTING = "129+650"
DESIGN = "127+505"
DESIGN_M = 127505
SPAN = r"(\d+)\s*[x×]\s*(\d+(?:\.\d+)?)"
RULE = "proposed-bridge-span-arrangement"


class Span(Record):
    count: int
    metres: Decimal

    def label(self):
        return f"{self.count} × {format(self.metres.normalize(), 'f')} m"


class Observation(Record):
    evidence: Evidence
    proposed: Span | None = None
    existing: Span | None = None


def span(count, length):
    return Span(count=int(count), metres=Decimal(length))


def source(path, root):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return dict(file=path.relative_to(root).as_posix(), sha256=digest, field="proposed bridge spans",
                unit="m", read_quality="clear")


def drawing_read(text, evidence):
    """Read the two adjacent span cells only after the two labelled bridge chainages."""
    pairs = [m for m in extract_pairs(text) if m.groups() == (EXISTING, DESIGN, "MNB")]
    if len(pairs) == 1:
        match = pairs[0]
        detail = re.match(r"\s+DISMANTLE\s+RE-CONS\.\s+" + SPAN + r"\s*M\s+" + SPAN + r"\s*M\b",
                          text[match.end():], re.I)
        if detail:
            count, length, new_count, new_length = detail.groups()
            evidence.raw_value = text[match.start():match.end()+detail.end()]
            return Observation(evidence=evidence, existing=span(count, length),
                               proposed=span(new_count, new_length))
    evidence.read_quality = "uncertain"
    return Observation(evidence=evidence)


def drawing_observations(path, root, pages):
    origin = source(path, root)
    with pdf.PdfDocument(path) as doc:
        for number, sheet in pages:
            page = doc[number-1]
            text = " ".join(page.get_textpage().get_text_bounded().split())
            evidence = Evidence(**origin, locator=dict(kind="pdf", page=number,
                detail=f"{sheet}, minor bridge structure detail, existing {EXISTING}, design {DESIGN}"),
                method="vector", raw_value="No uniquely readable existing/proposed span pair")
            yield drawing_read(text, evidence)


def schedule_observation(path, root):
    origin = source(path, root)
    with pdfplumber.open(path) as doc:
        page = doc.pages[39]
        text = page.extract_text()
        locator = dict(kind="pdf", page=40, detail="§7.3.1(i), Minor Bridge table")
        ref = Evidence(**origin, locator=locator, method="vector", raw_value="Unresolved schedule row")
        rows = re.findall(r"^(\d+) 127\+505 (" + SPAN + r")\s", text, re.I | re.M)
        if "Minor Bridge" in text and "Proposed Span" in text and len(rows) == 1:
            serial, raw, count, length = rows[0]
            ref.raw_value = raw
            ref.locator.detail += f", row {serial}, design {DESIGN}"
            return Observation(evidence=ref, proposed=span(count, length))
        ref.read_quality = "uncertain"
        return Observation(evidence=ref)


def boq_observation(path, root):
    origin = source(path, root)
    with closing(load_workbook(path, read_only=True, data_only=False)) as book:
        sheet = book["Bridge"]
        rows = sheet.iter_rows(min_row=3, max_col=7, values_only=True)
        header = next(rows)
        ref = Evidence(**origin, revision="R4", locator=dict(kind="xlsx", sheet="Bridge", cells="E3:G3"),
                       method="workbook", raw_value="Unresolved proposed span cells")
        matches = [(i, r) for i, r in enumerate(rows, 4) if r[1:3] == (DESIGN_M, "Minor Bridge")]
        if "Proposed structure" in str(header[4]) and len(matches) == 1:
            i, row = matches[0]
            ref.locator.cells = f"E{i}:G{i}"
            ref.raw_value = " ".join(map(str, row[4:7]))
            match = re.fullmatch(SPAN, ref.raw_value, re.I)
            if match:
                return Observation(evidence=ref, proposed=span(*match.groups()))
        ref.read_quality = "uncertain"
        return Observation(evidence=ref)


def compare(readings):
    """Compare count and individual span length; each operand is a proposed arrangement."""
    refs = [r.evidence for r in readings]
    uncertain = any(r.proposed is None or r.evidence.read_quality == "uncertain" for r in readings)
    if not uncertain and all(r.proposed == readings[0].proposed for r in readings):
        return None
    revision_key = json.dumps([RULE, "1", DESIGN_M, [r.model_dump() for r in refs]], sort_keys=True)
    summary = []
    for reading in readings:
        value = reading.proposed.label() if reading.proposed else "unresolved"
        locator = reading.evidence.locator
        place = f"p. {locator.page}" if locator.kind == "pdf" else f"{locator.sheet}!{locator.cells}"
        summary.append(f"{reading.evidence.file} ({place}): {value}")
    return Finding(id=hashlib.sha256(revision_key.encode()).hexdigest(), rule=RULE, rule_version="1",
        module="drawings", location=Chainage(project="NH-753B", alignment="design", side="unspecified",
            kind="point", start_m=DESIGN_M, source=refs[0]),
        title=f"Verify proposed minor bridge spans at Ch. {DESIGN}",
        status="unresolved" if uncertain else "discrepancy", severity=None if uncertain else "Major",
        evidence=refs, comparison="; ".join(summary),
        suggested_action="Confirm the approved GAD, reconcile the BOQ span inputs and review pier, foundation and deck quantities.")


def audit_bridge(root: Path, db: Path):
    if db.resolve().is_relative_to(root.resolve()):
        raise ValueError("Place the database outside the source directory")
    schedule = schedule_observation(only_source(root, "Schedule B (*.pdf"), root)
    readings = [schedule]
    readings.extend(drawing_observations(only_source(root, "*Plan & Profile.pdf"), root,
                                         [(13, "P&P sheet 12"), (67, "SR/4")]))
    readings.extend(drawing_observations(only_source(root, "*Furniture Drawing.pdf"), root,
                                         [(13, "RF sheet 12")]))
    readings.append(boq_observation(only_source(root, "Cost Estimate*R4*.xlsx"), root))
    finding = compare(readings)
    result = dict(design_m=DESIGN_M, existing_m=129650,
                  status=finding.status if finding else "pass",
                  observations=[r.model_dump(mode="json") for r in readings],
                  finding=finding.model_dump(mode="json") if finding else None)
    revisions = "|".join(r.evidence.sha256 for r in readings)
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS bridge_span_checks (
            design_m INTEGER, revision_set TEXT, record_json TEXT NOT NULL,
            PRIMARY KEY(design_m, revision_set))""")
        conn.execute("INSERT OR REPLACE INTO bridge_span_checks VALUES (?, ?, ?)",
                     (DESIGN_M, revisions, json.dumps(result)))
    return result
