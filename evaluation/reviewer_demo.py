"""Run from the project root with .venv/bin/python evaluation/reviewer_demo.py."""
import json
import tempfile
from collections import Counter
from contextlib import closing, redirect_stdout
from pathlib import Path

from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

from nh753b.__main__ import main
from nh753b.app import locator
from nh753b.models import Evidence, Excel
from nh753b.reviewer import connect, review_items, source_preview


def launch_demo(database, root):
    from unittest.mock import patch
    from nh753b.app import main

    with patch("sys.argv", ["app", "--db", database, "--root", root]):
        main()


def populate(directory, root):
    db = directory / "review.sqlite"
    commands = [
        ["ingest", "--input", str(root)],
        ["tcs", "--input", str(root / "Typical Cross Sections/TCS Schedule NH-753B (02-09-2026).pdf")],
        ["drawings", "--previews", str(directory / "drawings")],
        *[[name] for name in ("schedules", "anchors", "bridge-spans", "slip-roads",
                              "bus-shelters", "cost-labels", "citations")],
    ]
    for command in commands:
        with (directory / f"{command[0]}.json").open("w") as output, redirect_stdout(output):
            if command[0] != "ingest":
                command += ["--root", str(root)]
            main(command + ["--db", str(db)])
    return db


def check_image(image):
    image.load()
    assert min(image.size) > 1 and image.convert("L").getextrema()[0] < image.convert("L").getextrema()[1]


def check_drawing_regions(node, root, seen):
    if isinstance(node, dict):
        if node.get("locator", {}).get("bbox"):
            ref = Evidence.model_validate_json(json.dumps(node))
            key = (ref.sha256, ref.locator.page, ref.locator.bbox)
            if key not in seen:
                check_image(source_preview(root, ref))
                seen.add(key)
        else:
            for value in node.values():
                check_drawing_regions(value, root, seen)
    elif isinstance(node, list):
        for value in node:
            check_drawing_regions(value, root, seen)


def verify(database, root):
    with closing(connect(database)) as db:
        findings = [i.finding for i in review_items(db)]
        assert len(findings) == 7, "Unexpected finding count for the sample"
        regions = set()
        for raw, in db.execute("SELECT record_json FROM tcs_drawings"):
            check_drawing_regions(json.loads(raw), root, regions)
    counts = Counter()
    session = AppTest.from_function(launch_demo, args=(str(database), str(root)), default_timeout=60)
    app = session.run()
    for finding in findings:
        app.sidebar.selectbox[0].select(finding.id).run()
        assert app.header[0].value == finding.title
        for i, ref in enumerate(finding.evidence):
            app.selectbox(key=f"{finding.id}-1").select(i).run()
            assert not (app.exception or app.warning or app.error), (finding.title, locator(ref))
            pane = app.get("column")[0]
            assert pane.text[0].value == ref.file and pane.text[1].value == ref.raw_value
            assert locator(ref) in pane.caption[0].value
            loc = ref.locator
            if isinstance(loc, Excel):
                with closing(load_workbook(root / ref.file, read_only=True, data_only=False)) as book:
                    cells = book[loc.sheet][loc.cells]
                    if ":" not in loc.cells:
                        cells = ((cells,),)
                    expected = [{"Cell": c.coordinate, "Contents": str(c.value)} for row in cells for c in row]
                assert pane.table[0].value.to_dict("records") == expected, locator(ref)
                counts["workbook citations"] += 1
                counts["workbook cells"] += len(expected)
            else:
                assert pane.get("image")[0].proto.imgs[0].url, locator(ref)
                image = source_preview(root, ref)
                check_image(image)
                counts["crop citations" if loc.bbox else "full-page citations"] += 1
    return {"findings": len(findings), "distinct TCS evidence regions": len(regions), **counts}


if __name__ == "__main__":
    root = Path("reference material").resolve()
    Path("work").mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="reviewer-demo-", dir="work")).resolve()
    print(directory, flush=True)
    database = populate(directory, root)
    result = verify(database, root)
    (directory / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)
