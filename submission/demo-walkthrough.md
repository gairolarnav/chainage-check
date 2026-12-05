# Reviewer demonstration

Allow about five minutes after setup. Use the authorized NH-753B sample and a disposable demo database. Follow the installation and fresh-run commands in [Technical documentation](technical-documentation.md). A successful run lists seven findings in the sidebar with an empty chainage search.

| Step | Presenter action | Evidence to show |
|---|---|---|
| 1. Find the bridge | Select **design**, enter **127+505** and open **Verify proposed minor bridge spans**. Select Schedule B in one source pane and the R4 estimate in the other. | Schedule B p. 40, row 5 gives 1 × 36 m. The estimate opens Bridge!E8:G8 for 3 × 12 m. Switch a pane to Plan & Profile p. 13 and point out the separate existing and proposed callouts. |
| 2. Cross alignments | Switch to **existing** and enter **129+650**. | The same bridge returns because the drawing names both stations. Appendix A-IV does not supply a continuous conversion elsewhere. |
| 3. Inspect the drawing boundary | Clear the search. Select **TCS-1 embankment-height criteria differ**. | Read the drawing title on p. 2 beside TCS schedule p. 1, row 1. Ask which section applies at exactly 3 m. The distinction is visible in the two crops. |
| 4. Follow a quantity into the summary | Select **Slip-road quantity reconciliation**. Use the source selectors to show row 20, the Schedule B footer and the DPR summary. | The row spans 400 m but contributes 450 m. The published 23.84 km summary reproduces the schedule footer. Substituting 400 m would give 23.79 km, subject to approval. |
| 5. Record the officer response | In the demo database, select **Request clarification**, enter “Demo only — verify approved RHS limits”, and save. Refresh the page and reselect the finding. | The disposition, note and UTC timestamp reappear in the decision history. The original row comparison remains visible above it. |
| 6. Explain coverage | Open the frozen baseline report under evaluation/. | All nine held-out checks were unsupported. Zero explicit unresolved predictions were issued. The verified drawing and workbook previews demonstrate traceability on the supported families. |

**Acceptance record.** In the verified run, all 45 full-page citations and both cropped citations rendered. Five workbook citations opened seven cells with matching addresses and contents. All 82 distinct stored TCS regions produced nonblank images. The demo runner repeats the source-selector checks and writes the counts to verification.json alongside its database.
