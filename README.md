# NH-753B DPR Validator

## Description

A local review tool for the NH-753B Detailed Project Report (DPR). It checks chainage coverage, compares schedules and drawings with the Bill of Quantities (BOQ), and flags discrepancies in quantities, cost formulas and cited standards. The Streamlit reviewer displays the source evidence side by side and records officer decisions.

## Demo

Use Python 3.11+ and place the authorized sample in `reference material/` before running these commands from the repository root.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
mkdir -p work
python evaluation/reviewer_demo.py > work/demo-run.txt &&
  streamlit run src/nh753b/app.py -- --db "$(head -n 1 work/demo-run.txt)/review.sqlite"
```

Search design chainage **127+505** to compare the proposed **1 × 36 m** bridge span in the drawings with **3 × 12 m** in the estimate. [Demo walkthrough](submission/demo-walkthrough.md)

## Input Format

Keep the original filenames and folder structure of the authorized NH-753B sample. The checks read supported PDF schedules, drawings and DPR tables, plus the R4 Excel cost estimate (`.xlsx`). Obtain the sample separately. [Expected file inventory](evaluation/holdout-v1.toml)

## Output

The demo creates a SQLite review database, JSON audit summaries and highlighted drawing previews under `work/`. Findings include the competing values, source pages or cells, severity and suggested action. The verified sample run produced **7 findings with 52 citations**. [Sample observations](submission/sample-observations.md)

## Limitations

- Extractors target specific NH-753B document layouts. The baseline supported **0 of 9** cases in the held-out curve, pavement and traffic source families. [Evaluation report](evaluation/baseline-5fdbb90.md)
- Existing-to-design chainage matching requires an explicit asset anchor. Ambiguous reads and matches require officer review.
- The tool flags document discrepancies. Engineering approval and the choice of governing standard remain with the reviewing officer.
