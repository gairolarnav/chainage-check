# Baseline 5fdbb90 on holdout v1

The baseline inventoried all 15 frozen source revisions. It evaluated **0 of 9 held-out cases**. All three labelled discrepancies went undetected, giving end-to-end discrepancy recall of **0/3**. The experiment measures coverage on three reserved families from one project. The labels came from a single source review and await independent officer adjudication.

| Module | Gold pass / discrepancy / unresolved | Unsupported | Explicit unresolved predictions | Case coverage | End-to-end discrepancy recall |
| --- | --- | ---: | ---: | ---: | ---: |
| Location | 1 / 1 / 1 | 3 | 0 | 0/3 | 0/1 |
| Totals and citations | 2 / 2 / 1 | 5 | 0 | 0/5 | 0/2 |
| Reference lookup | 0 / 0 / 1 | 1 | 0 | 0/1 | N/A (0/0) |
| Drawings | 0 / 0 / 0 | 0 | 0 | N/A (0/0) | N/A (0/0) |
| **All** | **3 / 3 / 3** | **9** | **0** | **0/9** | **0/3** |

Every module emitted zero passes, discrepancy flags and source locators for these cases. Precision (correct flags / flags), abstention among supported cases (explicit unresolved / supported) and locator accuracy (correct / emitted locators) each have denominator zero in every module. No supported case lacked a prediction. Coverage counts cases within the baseline's audit scope over all cases. End-to-end recall counts all labelled discrepancies, including those on unsupported inputs.

## Case accounting

| Held-out family | Frozen case IDs | Baseline scope |
| --- | --- | --- |
| Curve workbook | curve-join, widening-boundary, summit-k | Workbook checks target bridge quantities and project-cost formulas in the R4 estimate. No curve or widening grid is read. |
| Pavement design report | crust-sum, crust-range, pit-design-station | The baseline extracts schedule and drawing chainages and specific DPR summary rows. It has no trial-pit table reader. |
| Traffic survey report | netrang-day-total, sagbara-survey-start, netrang-bus-count | No audit reads the traffic-class counts or survey dates in this report. |

## Reproduction

Run `sh evaluation/replay-baseline.sh` from the project root. It exports the source tree of commit `5fdbb907ee6bfbdaf9a43a4a65563af813a0261f`, inventories the inputs, and runs all nine extraction and audit commands in a new directory under `work/`. Baseline input selectors were reviewed against the three reserved families. The scorer checks the frozen manifest hash, all inventory paths and hashes, and every persisted audit table for held-out source paths or hashes. Contrary evidence or an incomplete replay stops scoring. The local `score.json` records each case outcome and all metric numerators and denominators.
