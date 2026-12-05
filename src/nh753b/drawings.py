"""Extract and compare the two widening cross sections on the NH-753B R1 sheets."""
import hashlib
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pdfplumber
import pypdfium2 as pdf
from PIL import Image, ImageDraw

from .anchors import only_source
from .drawing_tables import read_panel, reference_digits
from .models import Evidence, Finding
from .schedules import station
from .tcs import parse_schedule


def display_box(page, bounds):
    """Convert unrotated PDF coordinates to fractions of the displayed landscape page."""
    if page.get_rotation() != 270 or page.get_bbox()[:2] != (0, 0):
        raise ValueError("Unresolved drawing orientation")
    left, bottom, right, top = bounds
    width, height = page.get_size()
    return (1-top/width, 1-right/height, 1-bottom/width, 1-left/height)


def combined_box(items):
    boxes = [item[1] for item in items]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def extract_sheet(page, code, cite, bold):
    textpage = page.get_textpage()
    labels = []
    for obj in page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_TEXT]):
        obj.textpage = textpage
        text = obj.extract().strip()
        if text:
            labels.append((text, display_box(page, obj.get_bounds())))
    if not any(text == code for text, _ in labels):
        raise ValueError(f"Unresolved sheet identity: {code}")
    title = sorted((item for item in labels if item[1][0] > .55 and
                    re.search(r"4-LANE CARRIAGEWAY|EMBANKMENT HEIGHT", item[0], re.I)),
                   key=lambda item: item[1][1])
    if len(title) != 2:
        raise ValueError(f"Unresolved {code} title")
    title_ref = cite("TCS title", " ".join(t for t, _ in title), combined_box(title))

    # The two VARIES segments lie immediately outside the measured shoulder-to-shoulder stack.
    limits = sorted((b for text, b in labels if text == "VARIES" and b[1] < .35))
    if len(limits) != 2 or abs(limits[0][1] - limits[1][1]) > .004:
        raise ValueError(f"Unresolved {code} dimension band")
    band_y = limits[0][1]
    numbers = [(t, b) for t, b in labels if t.isdigit()]
    chain = sorted(((t, b) for t, b in numbers if abs(b[1]-band_y) < .006
                    and limits[0][2] < b[0] < limits[1][0]), key=lambda item: item[1][0])
    overall = sorted(((t, b) for t, b in numbers if b[1] < band_y and .46 < b[0] < .54),
                     key=lambda item: item[1][1])
    median = sorted(((t, b) for t, b in numbers if band_y+.01 < b[1] < band_y+.09
                     and .46 < b[0] < .54), key=lambda item: item[1][0])
    if (len(chain), len(overall), len(median)) != (7, 2, 3):
        raise ValueError(f"Unresolved {code} dimension hierarchy")
    names = ["left earthen shoulder", "left paved shoulder", "left carriageway", "centre assembly",
             "right carriageway", "right paved shoulder", "right earthen shoulder"]
    dimensions = {name: cite(name, t, b, unit="mm") for name, (t, b) in zip(names, chain)}
    for name, (t, b) in zip(["minimum PROW", "overall width"], overall):
        dimensions[name] = cite(name, t, b, unit="mm")
    for name, (t, b) in zip(["left shy distance", "barrier", "right shy distance"], median):
        dimensions[name] = cite(name, t, b, unit="mm")

    panels = []
    for obj in page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]):
        box = display_box(page, obj.get_bounds())
        if box[0] < .55 and box[1] > .65 and box[3] < .91 and box[2]-box[0] > .10:
            panels.append((box, obj.get_bitmap().to_pil().transpose(Image.Transpose.ROTATE_90)))
    panels.sort(key=lambda pair: pair[0][0])
    if not panels:
        raise ValueError(f"No location panels on {code}")
    templates = reference_digits([image for _, image in panels])
    locations, totals = [], []
    for (x0, y0, x1, y1), image in panels:
        for values, (l, t, r, b) in read_panel(image, templates, bold):
            bbox = (x0+l/image.width*(x1-x0), y0+t/image.height*(y1-y0),
                    x0+r/image.width*(x1-x0), y0+b/image.height*(y1-y0))
            if len(values) == 1:
                totals.append(cite("location table total", values[0], bbox, method="ocr", unit="m"))
                continue
            serial, start, end, length = values
            if int(serial) != len(locations)+1:
                raise ValueError("Unresolved drawing-table serial sequence")
            locations.append(dict(serial=int(serial), start_m=station(start), end_m=station(end),
                length_m=int(Decimal(length)), evidence=cite(f"location row {serial}", " ".join(values),
                                                            bbox, method="ocr")))
    if len(totals) != 1:
        raise ValueError("Unresolved printed location total")
    return dict(title=title_ref, dimensions=dimensions, components=names,
                locations=locations, total=totals[0])


def height_condition(text):
    match = re.search(r"(<=|>=|[<>≤≥])\s*(\d+(?:\.\d+)?)\s*m\b", text, re.I)
    if not match:
        raise ValueError(f"Unresolved height condition in {text}")
    operator, metres = match.groups()
    return {"<=": "≤", ">=": "≥"}.get(operator, operator), Decimal(metres)


def check_sheet(sheet, rows):
    dimensions = sheet["dimensions"]
    parts = [dimensions[name] for name in sheet["components"]]
    width = sum(int(part.raw_value) for part in parts)
    draw_rows = Counter((r["start_m"], r["end_m"], r["length_m"]) for r in sheet["locations"])
    schedule_rows = Counter((r.extent.start_m, r.extent.end_m, r.length_m) for r in rows)
    return dict(calculated_width_mm=width, width_agrees=width == int(dimensions["overall width"].raw_value),
                location_rows_agree=draw_rows == schedule_rows,
                location_total_agrees=sum(r["length_m"] for r in sheet["locations"]) ==
                                      int(sheet["total"].raw_value))


def compare_title(code, drawing, schedule):
    if height_condition(drawing.raw_value) == height_condition(schedule.raw_value):
        return None
    key = "|".join([code, drawing.sha256, schedule.sha256, schedule.locator.detail, "height-v1"])
    return Finding(id=hashlib.sha256(key.encode()).hexdigest(), rule="embankment-height",
        rule_version="1", module="drawings", status="discrepancy", severity="Major",
        title=f"{code} embankment-height criteria differ", evidence=[drawing, schedule],
        comparison=f"{drawing.raw_value} versus {schedule.raw_value}",
        suggested_action="Confirm which cross section governs the boundary height and align the title and schedule.")


def highlighted_page(page, evidence, output):
    image = page.render(scale=1.5).to_pil().convert("RGB")
    draw = ImageDraw.Draw(image)
    for ref in evidence:
        x0, y0, x1, y1 = ref.locator.bbox
        draw.rectangle((x0*image.width, y0*image.height, x1*image.width, y1*image.height),
                       outline="#c73510", width=2)
    image.save(output)


def import_drawings(root: Path, db: Path, previews: Path | None = None):
    if any(p.resolve().is_relative_to(root.resolve()) for p in (db, previews) if p is not None):
        raise ValueError("Place derived outputs outside the source directory")
    path = only_source(root, "*TCS -02*.pdf")
    schedule = only_source(root, "TCS Schedule*.pdf")
    rows = parse_schedule(schedule, root)
    results, summary, bold = [], {}, {}
    if previews:
        previews.mkdir(parents=True, exist_ok=True)
    with path.open("rb") as stream, pdfplumber.open(schedule) as tables:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with pdf.PdfDocument(stream) as document:
            for index in (1, 2):
                code = f"TCS-{index}"
                page = document[index]

                def cite(field, raw, bbox, method="vector", unit=None):
                    return Evidence(file=path.relative_to(root).as_posix(), sha256=digest,
                        locator=dict(kind="pdf", page=index+1, detail=f"{code}, {field}", bbox=bbox),
                        field=field, raw_value=raw, unit=unit, method=method, read_quality="clear")

                sheet = extract_sheet(page, code, cite, bold)
                selected = [row for row in rows if row.tcs == code]
                if not selected:
                    raise ValueError(f"No schedule evidence for {code}")
                checks = check_sheet(sheet, selected)
                findings = []
                # A single cited row represents repeated identical schedule descriptions.
                descriptions = {}
                for row in selected:
                    descriptions.setdefault(row.description, row)
                for description, row in descriptions.items():
                    ref = row.extent.source.model_copy(deep=True)
                    source_page = tables.pages[ref.locator.page-1]
                    hits = source_page.search(ref.raw_value, regex=False)
                    if len(hits) != 1:
                        raise ValueError(f"Unresolved schedule coordinates for {ref.locator.detail}")
                    hit = hits[0]
                    ref.locator.bbox = (hit["x0"]/source_page.width, hit["top"]/source_page.height,
                                        hit["x1"]/source_page.width, hit["bottom"]/source_page.height)
                    finding = compare_title(code, sheet["title"], ref)
                    if finding:
                        findings.append(finding)
                        if previews:
                            with pdf.PdfDocument(schedule) as schedule_pdf:
                                highlighted_page(schedule_pdf[ref.locator.page-1], [ref],
                                                 previews / f"{code}-schedule-row-{row.serial}.png")
                if previews:
                    highlights = [sheet["title"], *sheet["dimensions"].values(), sheet["total"]]
                    highlighted_page(page, highlights + [r["evidence"] for r in sheet["locations"]],
                                     previews / f"{code}.png")
                summary[code] = dict(**checks, locations=len(sheet["locations"]), findings=len(findings))
                results.append((digest, selected[0].extent.source.sha256, code,
                                json.dumps(dict(**sheet, checks=checks, findings=findings),
                                           default=lambda record: record.model_dump())))
    db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS tcs_drawings (
            drawing_sha256 TEXT, schedule_sha256 TEXT, code TEXT, record_json TEXT NOT NULL,
            PRIMARY KEY(drawing_sha256, schedule_sha256, code))""")
        conn.executemany("INSERT OR REPLACE INTO tcs_drawings VALUES (?,?,?,?)", results)
    return summary
