# Session log: opr-029-definition-rpt-codes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-029

## Summary
OPR-029 done, stacked on #482 (OPR-008): public `MetricService.definition(principal, metric_id)` and eight `report_*` catalog entries for the `RPT-001..008` codes. Tests written first (failed), now pass. Contract catalog edit (additive, version stays 0.2.0 because contracts/tool-api.md cites it).

## Files touched
- services/operate/metrics/service.py: `definition()`, placed after `_principal` so it does not touch the hunks #516 edits (catalog, get, _check_params)
- contracts/tool-api-error-catalog.json: 8 entries `report_<reason>` (en and ar, review unreviewed)
- services/operate/tests/{metrics,reports,toolapi}: new tests; entry count 21 to 29
- docs/PLAN.md: OPR-029 row set doing

## Decisions
- `definition()` is permission-checked and returns a read-only dict (no formula or sources); unknown and unreadable both refuse MET-001 (no oracle). Arabic catalog text is unreviewed.

## Tokens or cost
Approximate: small.

## Next step
Switch `ReportBuilder._defs()` (builder.py, outside this row's paths) to `definition()`; i18n catalog entries for RPT- codes; native Arabic review. Merge main/#516 into this branch when it lands.
