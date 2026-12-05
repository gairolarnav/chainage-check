# NH-753B DPR Validator

The validator runs locally. A Python command-line application reads project documents and writes audit records to SQLite. A Streamlit reviewer reads those records, opens the cited evidence from the original files and saves the officer’s decision.

## Data flow

1. **Identify the source revision.** The inventory records each file’s relative path, format and SHA-256 digest. Document-specific extractors read the supported schedules, drawings, DPR tables and estimate sheets from the read-only source directory.
2. **Extract evidence.** pdfplumber reads PDF text and coordinates. NumPy and Pillow recognize digits in the supported typical cross-section (TCS) drawing grids. openpyxl reads worksheet cells and formulas. Each extracted value carries its source revision and locator.
3. **Compare and persist.** Audit modules normalize values into comparable units and apply deterministic rules. SQLite stores schedule rows, asset anchors and module-specific audit records. Findings are embedded in the audit records alongside the evidence used for the comparison.
4. **Resolve a finding.** The reviewer loads the findings and filters them by alignment and chainage. It verifies the cited file’s digest before rendering a PDF page or crop with PDFium, or displaying the addressed workbook cells. Saving a disposition appends a separate decision record keyed to the finding.

## Validation modules

| Module | Inputs | Responsibility |
|---|---|---|
| Chainage and assets | TCS schedule, Schedule A structures, Schedule C facilities and plantation stretches, Schedule D speed deviations, bridge drawing callouts | Check interval lengths and corridor coverage. Preserve side and alignment. Link existing and design bridge stations through documented asset anchors. |
| Drawings | TCS titles, location grids and dimension stacks, Schedule B, plan and profile sheets, road furniture drawings and the R4 estimate | Compare cross-section criteria and locations, reconcile component widths with overall widths, and compare proposed span counts and lengths across sources. |
| Totals and citations | Schedules B, C and D, DPR summary and cost tables, R4 estimate formulas | Trace quantities from rows to totals, reconcile side-specific asset counts, compare cost labels with formula operands, and identify conflicting manual or circular references. |

## Records and comparison rules

| Record | Information retained |
|---|---|
| Source evidence | File path and digest, revision label when available, raw value, unit, extraction method and read quality. A PDF locator contains a one-based page, source detail and optional normalized crop coordinates. A workbook locator identifies a sheet and cell or range. |
| Chainage | Project, alignment, side and source evidence. A point has one station in integer metres. An interval also has an end station. |
| Finding | Stable identity, rule and version, module, optional location, comparison, cited evidence and suggested action. A discrepancy requires a severity and at least two evidence entries. An uncertain operand routes the comparison to unresolved review. |
| Officer decision | Finding identity, disposition, reason and UTC timestamp. Each decision remains in the finding’s review history. |

**Spatial joins.** A shared boundary belongs to the interval that starts there. The final interval also includes the corridor endpoint. Opposite-side assets remain distinct at the same station. Cross-alignment matches require a documented anchor for that asset. Continuity checks apply only to tables that declare complete coverage.

**Storage boundary.** SQLite keys extracted records by source revision and row, asset or audit identity. Repeating an import for the same inputs updates the corresponding records. Original documents remain in the source directory. The database, extracted outputs and optional highlighted drawing previews live under the local work directory.
