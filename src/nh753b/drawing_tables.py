"""Read ruled numeric cells in the embedded TCS location panels."""
import re

import numpy as np
from PIL import Image


def runs(mask):
    """Half-open runs of true pixels along one axis."""
    edges = np.flatnonzero(np.diff(mask, prepend=False, append=False))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def grid(image):
    ink = np.asarray(image.convert("L")) < 128
    horizontal = runs(ink.mean(axis=1) > 0.85)
    vertical = runs(ink.mean(axis=0) > 0.60)
    if len(vertical) != 5 or len(horizontal) < 4:
        raise ValueError("Unresolved TCS grid lines")
    xs = [(a[1], b[0]) for a, b in zip(vertical, vertical[1:])]
    # The first two bands contain the TCS identifier and column headings.
    ys = [(a[1], b[0]) for a, b in zip(horizontal[2:], horizontal[3:])]
    return ink, xs, ys


def glyphs(cell):
    result = []
    for left, right in runs(cell.any(axis=0)):
        part = cell[:, left:right]
        ys = np.flatnonzero(part.any(axis=1))
        part = part[ys[0]:ys[-1]+1]
        result.append(part)
    return result


def signature(glyph):
    return np.asarray(Image.fromarray(glyph.astype("uint8") * 255).resize(
        (20, 32), Image.Resampling.BILINEAR), dtype=float) / 255


def reference_digits(panels):
    # The first ten printed serials provide examples of all digits in this sheet's font.
    templates = {}
    serial = 0
    for panel in panels:
        ink, xs, ys = grid(panel)
        left, right = xs[0]
        for top, bottom in ys:
            serial += 1
            parts = glyphs(ink[top:bottom, left:right])
            for digit, part in zip(str(serial), parts, strict=True):
                templates[digit] = signature(part)
            if serial == 1:
                l, r = xs[1]
                station = glyphs(ink[top:bottom, l:r])
                if len(station) != 7:
                    raise ValueError("Unreadable reference station in the first grid row")
                templates["+"] = signature(station[3])
            if serial == 10:
                return templates
    raise ValueError("Unresolved numeric font calibration")


def read_cell(cell, templates, bold=None):
    text = ""
    for part in glyphs(cell):
        h, w = part.shape
        if h < cell.shape[0] * 0.18 and w < cell.shape[0] * 0.18:
            text += "."
            continue
        shape = signature(part)
        scores = []
        for digit, sample in templates.items():
            distance = float(np.abs(shape - sample).mean())
            if bold and digit in bold:
                distance = min(distance, float(np.abs(shape - bold[digit]).mean()))
            scores.append((distance, digit))
        scores.sort()
        if scores[0][0] > 0.29 or scores[1][0] - scores[0][0] < 0.015:
            raise ValueError(f"Unresolved numeric glyph: {scores[:2]}")
        text += scores[0][1]
    return text


def read_panel(image, templates, bold):
    ink, xs, ys = grid(image)
    for top, bottom in ys:
        # The total row has merged cells across the first three columns.
        middle = (top + bottom) // 2
        is_total = not ink[middle, xs[0][1]]
        active = xs[-1:] if is_total else xs
        bounds = (xs[0][0], top, xs[-1][1], bottom)
        try:
            values = [read_cell(ink[top:bottom, left:right], templates, bold if is_total else None)
                      for left, right in active]
            patterns = [r"\d+"] if is_total else [r"\d+", r"\d+\+\d{3}", r"\d+\+\d{3}", r"\d+(?:\.0+)?"]
            if not all(re.fullmatch(p, v) for p, v in zip(patterns, values, strict=True)):
                raise ValueError(f"Unresolved TCS cells: {values}")
            if is_total:
                left, right = xs[-1]
                parts = glyphs(ink[top:bottom, left:right])
                bold.update((digit, signature(part)) for digit, part in zip(values[0], parts, strict=True))
        except ValueError as exc:
            yield is_total, bounds, None, str(exc)
        else:
            yield is_total, bounds, values, None
