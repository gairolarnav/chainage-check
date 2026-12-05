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
    schema = commands.add_parser("schema", help="Print the JSON Schema for a record")
    schema.add_argument("record", choices=["chainage", "finding"])
    args = parser.parse_args(argv)
    if args.command == "schema":
        model = {"chainage": Chainage, "finding": Finding}[args.record]
        print(json.dumps(model.model_json_schema(), indent=2))
    else:
        try:
            print(json.dumps(ingest(args.input, args.db)))
        except (OSError, ValueError, sqlite3.Error) as exc:
            parser.exit(1, f"nh753b: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
