# NH-753B DPR Validator · Technical documentation

## Run the source package

Extract the ZIP into a new local directory. From the directory containing pyproject.toml, place the authorized NH-753B sample in `reference material/`, retaining its original filenames and subdirectories. The demo expects the 15 revisions listed in evaluation/holdout-v1.toml. Use Python 3.11 or later. The commands below use a POSIX shell.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
python -m pytest -q
mkdir -p work
python evaluation/reviewer_demo.py > work/demo-run.txt
cat work/demo-run.txt
demo_dir=$(head -n 1 work/demo-run.txt)
streamlit run src/nh753b/app.py -- --db "$demo_dir/review.sqlite"
```

The first line of demo-run.txt identifies the new run directory. Wait for the demo command to succeed before starting the reviewer. Each run has a separate database, audit summaries, drawing previews and verification.json. Choose the same database to resume a decision history. The packaged Streamlit configuration binds the server to the local computer.

## From document to observation

| Stage | Implementation | Contract and behavior |
|---|---|---|
| Identify revisions | inventory.py and SQLite | Scan the sample locally and key each revision by relative path and SHA-256. Audit readers select named documents, layouts and revisions. Inventory counts include files without an applicable audit. |
| Read schedules and locations | tcs.py, schedules.py, anchors.py | Keep the source row, station, alignment and side. Store stations as integer metres. Intervals include their start and exclude their end, except at the last corridor endpoint. Full-coverage checks apply to the TCS schedule. Plantation and speed-deviation tables list selected stretches. |
| Read drawings | drawings.py, drawing_tables.py, bridge_spans.py | Use PDF text and local image processing. NumPy and Pillow segment ruled cells and compare digit shapes from the supported sheets. Retain normalized source regions and distinguish dimension components from overall widths. Ambiguous reads produce review observations. |
| Audit quantities and citations | quantities.py, shelters.py, cost_labels.py, citations.py | Compare row operands and totals, count side-specific assets, inspect spreadsheet formula text, and normalize cited issuers, numbers, dates and editions. PDF text comes from pdfplumber. Workbook values and formulas come from openpyxl. |
| Review evidence | models.py, reviewer.py, app.py | Strict Pydantic models retain evidence quality, revision and PDF page/region or workbook sheet/cells. The viewer verifies the file hash before rendering with PDFium or reading workbook cells. Officer dispositions, reasons and UTC timestamps are stored in a separate history table. |

A finding contains a stable ID, rule and version, status, severity, compared operands, suggested action and evidence list. A discrepancy needs at least two evidence entries and a severity. An uncertain operand routes the comparison to unresolved review. SQLite stores audit records and their source identities. See the live contracts and command inventory with the following commands.

```sh
python -m nh753b schema chainage
python -m nh753b schema finding
python -m nh753b --help
```

For a targeted rerun, use the same database and source root, for example `python -m nh753b bridge-spans --root 'reference material' --db "$demo_dir/review.sqlite"`. The demo runner shows the working invocation for every audit.

## Verification and operating limits

The fresh sample run imported 114 existing structures, 21 shelter rows, 69 plantation stretches and 14 speed deviations. The supported TCS drawings supplied 37 and 16 location rows. Regression tests cover shared interval boundaries, opposite sides, repeat imports, uncertain reads and persistence of officer decisions. A source-preview warning calls for checking the available revision against its recorded hash.

The seven sample observations and their 52 working citations demonstrate source traceability. The nine held-out cases measure whether the baseline can apply checks to unseen sheet families. Baseline 5fdbb90 had 0/9 coverage and 0/3 discrepancy recall. All nine were unsupported, with zero explicit unresolved predictions. Independent label adjudication and unseen drawing-family testing remain open.

The frozen manifest, case counts and metric definitions are in [the evaluation report](../evaluation/baseline-5fdbb90.md). The historical replay script requires a Git checkout containing commit 5fdbb90. The packaged validator source matches that commit under src/nh753b. To check the score from the unpacked source package, run `python evaluation/score_baseline.py "$demo_dir/review.sqlite"` on the fresh demo database. This verifies the manifest, source inventory and populated audit tables before scoring.

Use authorized local engineering documents for appraisal. Sample material, crops, estimates and decision histories stay with the reviewing office. Additional drawing layouts, reference tables and governing technical provisions require their own extraction, applicability checks and evaluation.
