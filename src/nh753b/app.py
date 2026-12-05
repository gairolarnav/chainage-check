"""Local officer review screen."""
import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

import streamlit as st

from nh753b.models import Excel
from nh753b.reviewer import DECISIONS, connect, history, parse_search, review_items, save_decision, source_preview


def locator(ref):
    loc = ref.locator
    if isinstance(loc, Excel):
        return f"{loc.sheet}!{loc.cells}"
    return f"p. {loc.page} · {loc.detail}"


def evidence_pane(root, finding, side, default):
    refs = finding.evidence
    idx = st.selectbox(f"Source {side}", range(len(refs)), index=default,
                       format_func=lambda i: f"{i + 1}. {Path(refs[i].file).name} · {locator(refs[i])}",
                       key=f"{finding.id}-{side}")
    ref = refs[idx]
    st.text(ref.file)
    st.caption(f"{locator(ref)} · {ref.revision or 'Revision identified by hash'} · {ref.sha256[:12]}")
    st.text(ref.raw_value)
    st.caption(f"{ref.field} · {ref.method} · {ref.read_quality}")
    try:
        preview = source_preview(root, ref)
        if isinstance(preview, list):
            st.table(preview)
        else:
            st.image(preview)
    except (OSError, ValueError, IndexError, KeyError) as exc:
        st.warning(f"Source preview unavailable. {exc}")


def screen(db, root):
    items = review_items(db)
    axis = st.sidebar.radio("Alignment", ["design", "existing"])
    query = st.sidebar.text_input("Chainage", placeholder="127+505 or 127505")
    if query.strip():
        try:
            metres = parse_search(query)
        except ValueError as exc:
            st.warning(str(exc))
            return
        items = [i for i in items if i.matches(axis, metres)]
    if not items:
        st.info("No findings match this chainage." if query.strip() else "No saved findings. Run the project audits first.")
        return
    by_id = {i.finding.id: i.finding for i in items}
    selected = st.sidebar.selectbox(f"Findings ({len(items)})", list(by_id),
                                    format_func=lambda k: f"{by_id[k].title} · {k[:8]}")
    f = by_id[selected]
    st.header(f.title)
    st.caption(f"{f.status.capitalize()} · Severity {f.severity or 'unassigned'} · {f.rule} v{f.rule_version}")
    st.text(f.comparison)
    st.subheader("Suggested action")
    st.text(f.suggested_action)
    refs = f.evidence
    # Compare schedule/drawing operands with the workbook or summary when available.
    right = next((i for i, r in enumerate(refs) if isinstance(r.locator, Excel)), None)
    if right is None:
        right = next((i for i, r in enumerate(refs) if r.file != refs[0].file), min(1, len(refs)-1))
    panes = st.columns(2) if len(refs) > 1 else [st.container()]
    for side, pane in enumerate(panes):
        with pane:
            evidence_pane(root, f, side + 1, right if side else 0)
    st.subheader("Officer decision")
    with st.form(f"decision-{selected}", clear_on_submit=True):
        decision = st.selectbox("Disposition", DECISIONS, index=None)
        note = st.text_area("Reasoning")
        if st.form_submit_button("Save decision"):
            try:
                save_decision(db, selected, decision, note)
                st.success("Decision saved.")
            except ValueError as exc:
                st.warning(str(exc))
    records = history(db, selected)
    if records:
        st.table([{"Disposition": d, "Reasoning": r, "Time (UTC)": t} for d, r, t in records])
    else:
        st.caption("Pending officer review")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, default=Path("work/review.sqlite"))
    parser.add_argument("--root", type=Path, default=Path("reference material"))
    args = parser.parse_args()
    st.set_page_config(page_title="NH-753B reviewer", layout="wide")
    st.title("NH-753B appraisal review")
    if args.db.resolve().is_relative_to(args.root.resolve()):
        st.error("Choose a database outside the reference directory.")
        return
    try:
        with closing(connect(args.db)) as db:
            screen(db, args.root)
    except sqlite3.Error as exc:
        st.error(f"Review database unavailable. {exc}")


if __name__ == "__main__":
    main()
