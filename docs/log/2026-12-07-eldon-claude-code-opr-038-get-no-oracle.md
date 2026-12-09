# Session log: opr-038-get-no-oracle

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5 (advisor: Opus, read-only)
Plan IDs: OPR-038

## Summary
OPR-038 folded into PR #528: `MetricService.get()` refuses an unknown and an unreadable metric alike (MET-001, before any parameter check or event read), as `definition()` does, so a caller cannot probe which metric ids exist.

## Files touched
- services/operate/metrics/service.py: one combined check in `get()`; MET-002 is no longer raised (code kept in the catalog).
- services/operate/tests/metrics/test_metrics.py: unreadable now MET-001; new parametrised test covers unknown, non-string, unreadable with good and bad params, unknown with bad params, and asserts no event load.
- services/operate/tests/runtime/test_metric_tool.py: the tool now answers `metric_unknown` for unreadable metrics (expected change, same path).
- docs/PLAN.md: OPR-038 row added as done. The row also sits in open PR #538 as todo; whichever merges second keeps `done`.

## Task trail
- Coordinator dispatch (row-audit.md) asked for the fold into #528.
- Advisor (Opus, read-only) before done: no oracle left in get(), tests cover both cases, builder not made worse. Low: MET-002 is now unused; marked reserved in errors.py. The `metric_tool.py` mapping for MET-002 is left as dead code (outside this row's paths).

## Decisions
- None new; applies Eldon's #528 line-by-line item 1.

## Tokens or cost
Unknown.

## Next step
OPR-031 (builder through `definition()`) keeps RPT-003 versus RPT-004 from re-opening the oracle.
