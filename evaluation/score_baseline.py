"""Score the pinned replay after checking the baseline's source coverage."""
import hashlib
import json
import sqlite3
import sys
import tomllib
from collections import Counter
from contextlib import closing
from pathlib import Path

MANIFEST = Path(__file__).with_name("holdout-v1.toml")
DIGEST = "fe45f5c18f66d3072cecaf0820d718339b2b7dea07a72efa242b88bba6d777d7"
AUDIT_TABLES = (
    "tcs_rows", "schedule_assets", "bridge_anchors", "tcs_drawings",
    "bridge_span_checks", "slip_road_checks", "shelter_count_checks",
    "cost_label_checks", "schedule_d_citations",
)


def verify_replay(db, manifest):
    families = list(manifest["families"].values())
    expected = manifest["development_revisions"] | {f["file"]: f["sha256"] for f in families}
    inventory = set(db.execute("SELECT path, sha256 FROM source_revision"))
    if inventory != set(expected.items()):
        raise ValueError("Replay inventory differs from frozen revisions")
    # The pinned CLI has no rule for these three families. Check every persisted
    # extraction and audit table for contrary evidence before assigning unsupported.
    for table in AUDIT_TABLES:
        seen = False
        for row in db.execute(f"SELECT * FROM {table}"):
            seen = True
            payload = " ".join(str(value) for value in row)
            if any(f["sha256"] in payload or f["file"] in payload for f in families):
                raise ValueError(f"Held-out evidence in {table} requires case-level matching")
        if not seen:
            raise ValueError(f"Incomplete replay: {table} is empty")


def ratio(numerator, denominator):
    return {"numerator": numerator, "denominator": denominator,
            "rate": numerator / denominator if denominator else None}


def metrics(rows):
    labels = Counter(r["label"] for r in rows)
    predictions = Counter(r["prediction"] for r in rows)
    covered = sum(r["supported"] for r in rows)
    correct_flags = sum(r["prediction"] == r["label"] == "discrepancy" for r in rows)
    return {
        "cases": len(rows),
        "labels": {label: labels[label] for label in ("pass", "discrepancy", "unresolved")},
        "unsupported": len(rows) - covered,
        "supported_without_prediction": sum(r["supported"] and r["prediction"] is None for r in rows),
        "predictions": {p: predictions[p] for p in ("pass", "discrepancy", "unresolved")},
        "coverage": ratio(covered, len(rows)),
        "precision": ratio(correct_flags, predictions["discrepancy"]),
        "end_to_end_recall": ratio(correct_flags, labels["discrepancy"]),
        "abstention_among_supported": ratio(predictions["unresolved"], covered),
        "locator_accuracy": ratio(sum(r["correct_locators"] for r in rows),
                                  sum(r["emitted_locators"] for r in rows)),
    }


def score(path):
    raw = MANIFEST.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Holdout differs from the v1 freeze")
    manifest = tomllib.loads(raw.decode())
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        verify_replay(db, manifest)
    cases = [{**{k: c[k] for k in ("id", "family", "module", "label")},
              "supported": False, "prediction": None, "emitted_locators": 0, "correct_locators": 0}
             for c in manifest["cases"]]
    modules = sorted({c["module"] for c in cases} | {"drawings"})
    return {"baseline": manifest["baseline_commit"], "holdout_sha256": DIGEST, "cases": cases,
            "modules": {m: metrics([c for c in cases if c["module"] == m]) for m in modules},
            "overall": metrics(cases)}


if __name__ == "__main__":
    print(json.dumps(score(Path(sys.argv[1])), indent=2))
