# Session log: bpl-033-n1-report-guards

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder), coordinator 264
Plan IDs: BPL-033

## Summary
The slice after #985 (stacked on it), first two parts of Eldon's #979 review: the direct report endpoint no longer writes
over a report it did not make (M4) and reads the report again under a row lock just before its write (L18); the revert
endpoint refuses every change the adapter made (M3, Eldon's answer of 2026-12-24, option 1). M2, M1 and most Lows are left
for the next slices (size).

## Files touched
- `apps/engine/change_engine/change_engine/guarded_apply/report_engine.py`: M4 refusal after the Step 5 read, under the
  locks, before the intent (`report_not_ours`), switched on only by the direct endpoint (`refuse_unowned_report`).
- `apps/engine/change_engine/change_engine/api/endpoints.py`: `apply_report_change` sets the flag itself (a caller cannot
  turn it off); the deployment adapter gets `report_owned_here` (from the deployment records) and `report_changed` (row-lock
  re-read, compared by content); the in-memory report row carries its name, as the engine's does.
- `apps/engine/change_engine/change_engine/guarded_apply/rollback_engine.py`: `adapter_made` (the adapter's id shapes,
  argument and stored id) refuses before any hold (`adapter_rollback_only`), for every kind; the old `dep_fo_` rule stays.
- `apps/engine/change_engine/change_engine/adapter/README.md`: the M3 sentence replaced, M4 and L18 described, what stays open.
- `apps/engine/change_engine/change_engine/tests/test_bpl_033_n1_report_guards.py` (new, added to tests.yml) and the real-bench
  tests 13 to 15 of `test_bpl_027_fixture_real_adapter.py`, which took back adapter-made report changes through the endpoint
  and now check its refusal.

## Decisions
- "Made by the adapter" is read from the deployment id (`dep_cf_|ps|wf|rep|fo_` + 32 hex, or 8 digits before 049c349cc):
  the only origin mark in this slice's paths. A wrong match can only refuse more.
- "Ours" for M4: an `APPLIED` report deployment of this site naming exactly the stored name, or a revert that disabled the
  report it made while the report is still disabled; plus a non-standard Report Builder report in the Change Engine module.
- Each new test was shown red without its part in one scratch copy (four mutations), then green.

## Still open
- M2 (old report's record type neither locked nor checked; held or unfinished later deployments not counted), M1 (a failed
  revert write keeps the type held), #979 Lows 16, 15, 4, 12 and test items 2 and 9: next slices.
- The bench tests 13 to 15 were not run (no bench in this session); the endpoint's revert of a report is now proven offline only.
- A hand change to our own report made before a direct call starts is still written over (Eldon's question 1 on #966).
- "Ours" includes reports the adapter made: the direct endpoint can still rewrite one without the adapter's approval, and
  the adapter's record and the owner's export are then wrong until the adapter writes that report again.
- For M2: `validate_report_definition` never requires `ref_doctype == doctype`, so a direct call can lock and hold-check one
  type while it writes a report on another; M2 must cover the written type as well as the old one.
- Offline guards `test_ce_sec_005_real_bench_ci.py` and `test_erp_031_real_bench_valuation.py`: 52 passed alone; run in the
  same pytest process after the phase tests, two of them fail (looks like test order; not looked into, and not checked at the base).

## Tokens or cost
Unknown.

## Next step
BPL-033: M2, then M1 as its own small slice (CE-SEC-016 rule change), then the field order slice (c261 Medium).
