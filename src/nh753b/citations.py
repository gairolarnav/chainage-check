"""Normalize the references in Schedule D §2(a) and Annexure I §1."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pdfplumber

from .anchors import only_source
from .models import Evidence, Finding, Record


class Citation(Record):
    issuer: str | None
    number: str | None = None
    edition: str | None = None
    date: str | None = None
    evidence: Evidence


def issuer(text):
    for pattern, canonical in [(r"\bIRC\b|Indian Roads Congress", "IRC"),
                               (r"\bMoRT&?H\b|Ministry of Road Transport and Highways", "MoRTH"),
                               (r"\bNHAI\b|National Highways Authority of India", "NHAI")]:
        if re.search(pattern, text, re.I):
            return canonical
    return None


def iso_date(raw):
    value = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", raw, flags=re.I)
    value = " ".join(value.replace(",", " ").split())
    for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%d %B %Y"):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unresolved citation date {raw!r}")


def identifier(raw):
    value = re.sub(r"^Efile\s+No\.\s*", "", raw.strip(), flags=re.I)
    value = re.sub(r"\s*\(?Computer\s+No\..*$", "", value, flags=re.I | re.S)
    value = re.sub(r"\s*\((?:E)?\d{5,}\)\s*$", "", value, flags=re.I)
    return re.sub(r"\s+", "", value).replace("–", "-").replace("—", "-").upper()


def manual(ref):
    hits = re.findall(r"\bIRC\s*:\s*SP\s*:\s*(\d+)\s*[-–—]\s*(\d{4})\b", ref.raw_value, re.I)
    if len(set(hits)) != 1:
        return Citation(issuer=issuer(ref.raw_value), evidence=ref.model_copy(update={"read_quality":"uncertain"}))
    number, year = hits[0]
    return Citation(issuer="IRC", number=f"SP:{number}", edition=year, evidence=ref)


def compare_manuals(citations):
    if len(citations) < 2:
        raise ValueError("Need both governing-manual clauses")
    refs = [c.evidence for c in citations]
    uncertain = any(not c.number or not c.edition or c.evidence.read_quality == "uncertain" for c in citations)
    if not uncertain and len({(c.issuer, c.number, c.edition) for c in citations}) == 1:
        return None
    key = json.dumps([(r.sha256, r.locator.detail) for r in refs] + ["governing-manual-v1"])
    return Finding(id=hashlib.sha256(key.encode()).hexdigest(), rule="governing-manual",
        rule_version="1", module="totals_and_citations", status="unresolved" if uncertain else "discrepancy",
        severity=None if uncertain else "Major", title="Verify the Schedule D governing design manual",
        evidence=refs, comparison="; ".join(f"{c.evidence.locator.detail}: {c.issuer}:{c.number}-{c.edition}"
                                            for c in citations),
        suggested_action="Confirm the governing manual and amendments against the approved contract; reconcile the clauses before applying dependent design checks.")


def audit_citations(root: Path, db: Path):
    if db.resolve().is_relative_to(root.resolve()):
        raise ValueError("Place the database outside the source directory")
    path = only_source(root, "Schedule D (*.pdf")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with pdfplumber.open(stream) as doc:
            texts = [page.extract_text().split("Upgradation of Existing")[0] for page in doc.pages[:3]]
            tables = [doc.pages[n].extract_tables() for n in (2, 3)]

    def ref(page, clause, raw):
        return Evidence(file=path.relative_to(root).as_posix(), sha256=digest,
                        locator=dict(kind="pdf", page=page, detail=clause), field="cited requirement",
                        raw_value=raw.strip(), method="vector", read_quality="clear")

    def passage(text, pattern):
        hit = re.search(pattern, text, re.M | re.S)
        if not hit:
            raise ValueError(f"Cannot locate Schedule D clause matching {pattern}")
        return hit.group().strip()

    main = manual(ref(1, "§2(a)", passage(texts[0], r"^a\).*?(?=^b\))")))
    intro = passage(texts[1], r"^Four laning.*?(?=^All Materials)")
    annex = manual(ref(2, "Annexure I §1, opening paragraph", intro))
    clauses = {m[1]:m[0].strip() for m in re.finditer(r"^\(([a-h])\).*?(?=^\([a-h]\)|\Z)", texts[1], re.M | re.S)}
    repeat = manual(ref(2, "Annexure I §1(a)", clauses["a"]))
    manuals = [main, annex, repeat]
    citations = list(manuals)
    for letter in "bcdefghi":
        page = 3 if letter == "i" else 2
        raw = passage(texts[2], r"^\(i\).*?(?=^Where the specification)") if letter == "i" else clauses[letter]
        item = ref(page, f"Annexure I §1({letter})", raw)
        flat = " ".join(raw.split())
        if letter == "e":
            revision = re.search(r"\((\d+)(?:st|nd|rd|th) Revision\)", flat, re.I)
            citations.append(Citation(issuer=issuer(flat), edition=revision[1] if revision else None,
                                      evidence=item))
            continue
        m = re.search(r"\bNo\.?\s+(.+?)\s+dated\s+(\d{1,2}[./-]\d{1,2}[./-]\d{4})", flat, re.I)
        if not m:
            raise ValueError(f"Unresolved circular at {item.locator.detail}")
        # Read the issuer from the attribution preceding the number, not the subject.
        citations.append(Citation(issuer=issuer(flat[:m.start()]), number=identifier(m[1]),
                                  date=iso_date(m[2]), evidence=item))
    if not re.search(r"following circulars by MoRT&H", " ".join(texts[2].split()), re.I):
        raise ValueError("Cannot establish the Annexure I table issuer")
    for page, page_tables in enumerate(tables, 3):
        matches = [t for t in page_tables if t[0][1:3] == ["Policy Circular no.", "Dated"]]
        if len(matches) != 1:
            raise ValueError(f"Cannot identify circulars table on p. {page}")
        for serial, number, date, subject in matches[0][1:]:
            if not any((serial, number, date)):
                continue
            item = ref(page, f"Annexure I §1, MoRT&H circulars table row {serial}",
                       " | ".join([number, date, subject]))
            citations.append(Citation(issuer="MoRTH", number=identifier(number), date=iso_date(date), evidence=item))
    finding = compare_manuals(manuals)
    result = dict(citations=[c.model_dump() for c in citations], finding=finding.model_dump() if finding else None)
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS schedule_d_citations (sha256 TEXT PRIMARY KEY, record_json TEXT NOT NULL)")
        conn.execute("INSERT OR REPLACE INTO schedule_d_citations VALUES (?,?)", (digest, json.dumps(result)))
    return result
