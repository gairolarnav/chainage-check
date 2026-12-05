"""Audit the two additive project-cost labels using Table 10-1's own operands."""
import hashlib
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pdfplumber
from openpyxl import load_workbook

from .anchors import only_source
from .models import Evidence, Finding
from .quantities import evidence

SHEET = "RECAP (HAM)"


def label_terms(label):
    match = re.search(r"\(([A-Za-z]+(?:\+[A-Za-z]+)+)\):?\s*$", label.replace(" ", ""))
    if not match:
        raise ValueError(f"Unresolved additive cost label: {label}")
    return match[1].split("+")


def formula_terms(formula, symbols):
    if not isinstance(formula, str) or not re.fullmatch(r"=\+?C\d+(?:\+C\d+)+", formula):
        raise ValueError(f"Unresolved additive workbook formula: {formula}")
    cells = re.findall(r"C\d+", formula)
    if any(cell not in symbols for cell in cells):
        raise ValueError(f"Unknown cost operand in {formula}")
    return [symbols[cell] for cell in cells]


def reconcile(label, workbook_label, formula, symbols, amounts, printed):
    declared = label_terms(label)
    described = label_terms(workbook_label)
    actual = formula_terms(formula, symbols)
    if any(term not in amounts for term in declared + described + actual):
        raise ValueError("Unresolved cost operand in Table 10-1")
    label_sum = sum(amounts[t] for t in declared)
    formula_sum = sum(amounts[t] for t in actual)
    return dict(printed_rupees=str(printed), label_terms=declared, workbook_label_terms=described,
                workbook_formula=formula, workbook_terms=actual, label_sum_rupees=str(label_sum),
                formula_on_dpr_rupees=str(formula_sum), printed_minus_label_rupees=str(printed-label_sum),
                printed_minus_formula_rupees=str(printed-formula_sum),
                dpr_label_matches_formula=Counter(declared) == Counter(actual),
                workbook_label_matches_formula=Counter(described) == Counter(actual))


def audit_cost_labels(root: Path, db: Path):
    if db.resolve().is_relative_to(root.resolve()):
        raise ValueError("Place the database outside the source directory")
    report = only_source(root, "*Draft DPR*Main Report*R1.pdf")
    estimate = only_source(root, "Cost Estimate*R4*.xlsx")
    with report.open("rb") as stream:
        report_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with pdfplumber.open(stream) as doc:
            tables = [t for t in doc.pages[51].extract_tables() if t[0][-1] == "Amount (Rs.)"]
    if len(tables) != 1:
        raise ValueError("Cannot identify the cost table on DPR page 52")
    labels, amounts, refs = {}, {}, {}
    for symbol, description, amount in tables[0][1:]:
        key = symbol.strip("()") or "Total"
        if key in amounts or not re.fullmatch(r"Rs\. [\d,]+", amount):
            raise ValueError(f"Ambiguous cost row {key}")
        labels[key] = description
        amounts[key] = Decimal(amount.removeprefix("Rs. ").replace(",", ""))
        refs[key] = evidence(report, root, report_hash, 52, f"Table 10-1, row {key}",
                             f"{description} {amount}", "INR")

    results = {}
    with estimate.open("rb") as stream:
        book_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with closing(load_workbook(stream, read_only=True, data_only=False)) as book:
            rows = list(book[SHEET].iter_rows(min_row=29, max_row=45, max_col=3, values_only=True))
    symbols = {f"C{i}": str(symbol).strip("()") for i, (symbol, _, _) in enumerate(rows, 29) if symbol}
    for key, number in [("C", 35), ("Total", 45)]:
        symbol, description, formula = rows[number-29]
        if (symbol or "Total").strip("()") != key or not description.startswith(labels[key].split("(")[0].strip()):
            raise ValueError(f"Unexpected workbook row {number}")
        operands = re.findall(r"C\d+", str(formula))
        sources = [refs[key]]
        for cell, raw in [(f"B{number}", description), (f"C{number}", formula)]:
            sources.append(Evidence(file=estimate.relative_to(root).as_posix(), sha256=book_hash,
                revision="R4", locator=dict(kind="xlsx", sheet=SHEET, cells=cell),
                field="cost formula label" if cell.startswith("B") else "cost formula",
                raw_value=str(raw), method="workbook", read_quality="clear"))
        try:
            trace = reconcile(labels[key], description, formula, symbols, amounts, amounts[key])
            for term in dict.fromkeys(trace["label_terms"] + trace["workbook_terms"]):
                sources.append(refs[term])
            trace["operand_cells"] = {cell: symbols[cell] for cell in operands}
            inconsistent = (not trace["dpr_label_matches_formula"] or not trace["workbook_label_matches_formula"]
                            or Decimal(trace["printed_minus_label_rupees"]) != 0)
            status = "discrepancy" if inconsistent else "pass"
            comparison = (f"Printed INR {amounts[key]}; printed label sums to INR {trace['label_sum_rupees']}; "
                          f"R4 operand selection applied to the printed inputs sums to INR {trace['formula_on_dpr_rupees']}.")
        except ValueError as exc:
            trace, status, comparison = {}, "unresolved", str(exc)
        finding = None
        if status != "pass":
            finding = Finding(id=hashlib.sha256(f"cost-label-v1:{report_hash}:{book_hash}:{key}".encode()).hexdigest(),
                rule="project-cost-label", rule_version="1", module="totals_and_citations", status=status,
                severity="Major" if status == "discrepancy" else None, title=f"Review Table 10-1 row {key}",
                evidence=sources, comparison=comparison,
                suggested_action="Confirm the cost basis and reconcile both description fields to the approved formula.")
        results[key] = dict(status=status, trace=trace, finding=finding.model_dump() if finding else None)
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS cost_label_checks (
            report_hash TEXT, book_hash TEXT, record_json TEXT NOT NULL, PRIMARY KEY(report_hash,book_hash))""")
        conn.execute("INSERT OR REPLACE INTO cost_label_checks VALUES (?,?,?)",
                     (report_hash, book_hash, json.dumps(results)))
    return results
