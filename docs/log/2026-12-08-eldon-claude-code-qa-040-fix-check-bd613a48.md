# Session log: qa-040-fix-check-bd613a48

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-040

## Summary
Fixed the four Mediums from the partner's fix-check of PR #551 at bd613a48: a currency after a scale word, one-character record labels with a source phrase required for every figure, unsupported scales in grounding, and one currency recognizer bound to each field's own measure.

## Files touched
- evals/harness/numeric_grounding.py: `_currency_at` is the one currency recognizer for scale and unit and looks past a scale word ("2 lakh INR"). Unsupported-scale figures are never ground values. Labels under 3 characters are kept and match case-sensitively. A code under `invoice_currency` binds only to `invoice_*` fields. Each figure needs a source phrase (nearest in its sentence, else the last before it), otherwise it is reported as `unattributed`.
- evals/tests/test_numeric_grounding.py: new tests for each finding. The test helper adds a source phrase so older tests still test their own subject.
- evals/sets/numeric_grounding/cases.ndjson: added source phrases ("According to the records", "حسب السجلات") to answers that contain figures. Expected results are unchanged.

## Decisions
- A figure's source counts only when the answer states it with a source phrase. Record, measure and unit labels do not stand in for one, which matches the PLAN row wording "requiring the answer to attribute it to its source".

## Tokens or cost
Unknown.

## Next step
Partner re-review of #551.
