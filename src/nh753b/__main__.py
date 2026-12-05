import argparse
import json
import sqlite3
from pathlib import Path

from .inventory import ingest
from .models import Chainage, Finding


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="nh753b")
    commands = parser.add_subparsers(dest="command", required=True)
    inventory = commands.add_parser("ingest", help="Inventory local source revisions")
    inventory.add_argument("--input", required=True, type=Path)
    inventory.add_argument("--db", required=True, type=Path)
    tcs = commands.add_parser("tcs", help="Extract and audit the NH-753B TCS schedule")
    tcs.add_argument("--input", type=Path, required=True, help="Schedule PDF")
    tcs.add_argument("--root", type=Path, default=Path("reference material"))
    tcs.add_argument("--db", type=Path, required=True)
    schedules = commands.add_parser("schedules", help="Import A structures, C facilities and D speed deviations")
    schedules.add_argument("--root", type=Path, default=Path("reference material"))
    schedules.add_argument("--db", type=Path, required=True)
    anchors = commands.add_parser("anchors", help="Resolve exact Schedule A bridge anchors")
    anchors.add_argument("--root", type=Path, default=Path("reference material"))
    anchors.add_argument("--db", type=Path, required=True)
    drawings = commands.add_parser("drawings", help="Extract and check TCS-1 and TCS-2")
    drawings.add_argument("--root", type=Path, default=Path("reference material"))
    drawings.add_argument("--db", type=Path, required=True)
    drawings.add_argument("--previews", type=Path, help="Directory for highlighted evidence images")
    bridge = commands.add_parser("bridge-spans", help="Check the proposed spans at Ch. 127+505")
    bridge.add_argument("--root", type=Path, default=Path("reference material"))
    bridge.add_argument("--db", type=Path, required=True)
    quantities = commands.add_parser("slip-roads", help="Reconcile Schedule B row 20 and the slip-road total")
    quantities.add_argument("--root", type=Path, default=Path("reference material"))
    quantities.add_argument("--db", type=Path, required=True)
    shelters = commands.add_parser("bus-shelters", help="Reconcile Schedule C shelter counts with the DPR")
    shelters.add_argument("--root", type=Path, default=Path("reference material"))
    shelters.add_argument("--db", type=Path, required=True)
    costs = commands.add_parser("cost-labels", help="Check Table 10-1 project cost labels against R4 formulas")
    costs.add_argument("--root", type=Path, default=Path("reference material"))
    costs.add_argument("--db", type=Path, required=True)
    citations = commands.add_parser("citations", help="Audit Schedule D governing references")
    citations.add_argument("--root", type=Path, default=Path("reference material"))
    citations.add_argument("--db", type=Path, required=True)
    schema = commands.add_parser("schema", help="Print the JSON Schema for a record")
    schema.add_argument("record", choices=["chainage", "finding"])
    args = parser.parse_args(argv)
    if args.command == "schema":
        model = {"chainage": Chainage, "finding": Finding}[args.record]
        print(json.dumps(model.model_json_schema(), indent=2))
    else:
        try:
            if args.command == "tcs":
                from .tcs import audit, parse_schedule, save_rows
                if args.db.resolve().is_relative_to(args.root.resolve()):
                    raise ValueError("Place the database outside the source directory")
                rows = parse_schedule(args.input, args.root)
                result = audit(rows)
                save_rows(args.db, rows)
                print(json.dumps(result))
            elif args.command == "citations":
                from .citations import audit_citations
                print(json.dumps(audit_citations(args.root, args.db), ensure_ascii=False))
            elif args.command == "cost-labels":
                from .cost_labels import audit_cost_labels
                print(json.dumps(audit_cost_labels(args.root, args.db), ensure_ascii=False))
            elif args.command == "bus-shelters":
                from .shelters import audit_shelters
                print(json.dumps(audit_shelters(args.root, args.db), ensure_ascii=False))
            elif args.command == "slip-roads":
                from .quantities import audit_slip_roads
                print(json.dumps(audit_slip_roads(args.root, args.db), ensure_ascii=False))
            elif args.command == "bridge-spans":
                from .bridge_spans import audit_bridge
                print(json.dumps(audit_bridge(args.root, args.db), ensure_ascii=False))
            elif args.command == "drawings":
                from .drawings import import_drawings
                print(json.dumps(import_drawings(args.root, args.db, args.previews)))
            elif args.command == "anchors":
                from .anchors import import_anchors
                print(json.dumps(import_anchors(args.root, args.db)))
            elif args.command == "schedules":
                from .schedules import import_schedules
                print(json.dumps(import_schedules(args.root, args.db)))
            else:
                print(json.dumps(ingest(args.input, args.db)))
        except (OSError, ValueError, sqlite3.Error) as exc:
            parser.exit(1, f"nh753b: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
