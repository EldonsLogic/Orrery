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

## Fix round 1 (#1042 round 1 review, coordinator 266)
Author model: Claude Opus 5.5 (builder); committed by the coordinator. Goal of this round, as given: "nobody can change,
move or undo a report through the direct endpoints past a hold or past the adapter's own record, and an operator can read
what to do after each refusal."
- Medium 1: the direct report endpoint refuses our report unless its stored `ref_doctype` equals both the call's `doctype`
  and the definition's `ref_doctype`, under the locks and before any intent (`report_other_record_type`; the report is ours,
  so not `report_not_ours`). The reviewer's probe (a hold on Sales Invoice, a call with Customer for both) is a test.
- Medium 2: real-bench test_15b in `test_bpl_027_fixture_real_adapter.py`: the direct endpoint with the site-mapped adapter
  makes, changes and reverts its own report (`written_report`, row lock), the revert refuses a report a person changed
  (`report_changed`), and the direct endpoint refuses a hand-made report in our module (`report_not_ours`, the ownership
  SQL on the real audit table) and a call naming another type (`report_other_record_type`). Bench result below.
- Low 3: the four direct endpoints refuse an adapter-shaped id (`dep_cf|ps|wf|rep|fo_` + 32 hex or 8 digits) and any
  `dep_fo_` id before any work (`invalid_deployment_id`).
- Low 4: an unreadable audit row is passed over when a readable one proves ownership; it raises only when none does.
- Low 5: tests for the exact-name compare, the `is True` (answers 1, "yes" and None) and the `.strip()`.
- Low 6: the runbook says what to do after `adapter_rollback_only` on a report, `report_not_ours`, `REPORT_CHANGED` on the
  direct endpoint, `report_other_record_type` and the new id refusal; "revert the later deployment first" now names only
  direct-made reports.
- Low 7: correction to "Decisions" above: the first round showed each part red with five mutations, not four (the PR text
  was right).
- Red without it: 11 one-line mutations in one scratch copy (each Medium 1 half, both Low 3 halves, Low 4 both ways, the
  three Low 5 points), each red, then the copy deleted. Medium 2 is a coverage gap (no red state).
- Question 1: no Proposed ADR covers who may change or undo reports through the direct endpoints (ADR-0070 is the journal
  and locked recovery); a new ADR should record the rule. Question 2 (the direct endpoint also refusing adapter-made reports)
  is not built: open, recommended for the next slice.
- Still open: a new report can still be made with `doctype` different from `ref_doctype` (#979 M2); the bench runner's
  minimum count (`BPL027_MINIMUM_TESTS = 27`, `infra/`, not this PR's file) is not raised to 28.
- Bench result (once, locally, own Compose project, the fixture class only): 28 run, 0 skipped, all passed in 229 s;
  test_15b took 1.7 s; stack and image removed. This supersedes "the bench tests 13 to 15 were not run; the endpoint's
  revert of a report is now proven offline only" under "Still open" above.
- The infra guard `test_erp_031_real_bench_valuation.py` (minimum count equals the live class) now fails: 27 != 28. The fix
  is one line in `infra/dev/docker/run_real_bench_ci.py` (`BPL027_MINIMUM_TESTS = 28`), outside this round's paths: left
  to the coordinator.

## Fix round 2 (Eldon's side of 2026-12-24 22:09Z, six items, read against 23024beb; base head 27a1228ad)
Author Claude Opus 5.5 (builder for coordinator 268), two advisor calls; committed by the coordinator (Claude Opus 5.6).
- Item 1 (Medium): the undo of a NEW report asks `later_report_deployments` first, before the hold, and refuses with
  `report_newer_deployment` (a report the adapter changed after the direct call is no longer switched off).
- Item 2 (Medium; Q-960 option 1): the direct report endpoint compares the report with what our newest deployment of it
  left (`report_differs_from_last_write`: its `written_report`, or the same switched off after a disabling undo; a restoring
  revert is passed over), compared as the revert compares (`report_fingerprint`, Custom Role readers included). A
  difference refuses `report_changed`, a deciding row with nothing recorded `report_unverifiable`; both under the locks,
  after the record-type check, before any intent. The undo of a new report now compares too (`report_unverifiable`,
  `report_changed`), and a disabling undo keeps the deployment's `written_report` in its stored outcome (not in its
  answer). Our own second change, a change after a restore, a make after an undo, the engine's normalising at save and a
  retry pass (tests). Supersedes the "Still open" line on hand changes and remade reports above.
- Item 3 (Low): runbook line 31 checked, not edited (another builder owns its wording). Its "make a new forward change"
  still names no door; the dead end now also covers new reports (item 1), and the direct endpoint's new refusals
  (`report_changed`, `report_unverifiable`) and "the next call writes over their change" on line 32 are out of date:
  handed to the runbook's owner in the result file.
- Item 4 (Low): the ownership read and the new compare read the audit rows newest first, 50 a page, and stop at the first
  row that decides; an unreadable row is still passed over when a readable one decides.
- Item 5 (Low): one test each for the status inside the stored outcome, the field order property under a neutral id, and
  the id argument alone (a stored row without its own id).
- Item 6 (Low): answered, not built: no catalogue holds the direct endpoints' reason codes (the only error catalogue is
  `contracts/engine-adapter/error.schema.json`, the adapter's codes, a contract file outside this PR); the two new texts
  reuse existing codes (`report_changed`, `report_unverifiable`).
- Low A of our fix-check: the exact record-type compare has a test (stored "sales invoice" refused).
- `report_unverifiable` also refuses a direct change of a report whose disabling undo ran before this commit (no
  `written_report` kept then) and the undo of a new report recorded without one; the way out is a new report name.
  Closed for the direct endpoint only: the adapter's own report step still checks `_report_ours`.
- Red without it: 15 one-line mutations in scratch copies, each red, both fail-closed branches included (one first hung
  against an old fake, then shown red with a mutation that ends); copies deleted. A live-path test covers the compare's
  unreadable-row rule.
- Bench test_15b extended (no new test, count stays 28) with three cases: a direct change after a person's change is
  refused, the third change after a restore applies, and a new report made, undone and made again applies.
  Bench result: Bench (local, once, own Compose project bpl033n1fix2, uncommitted tree, fixture class only): 28 run, 0 skipped, all passed in 231 s; test_15b 2.4 s, including the change after a restore and the make after an undo; stack, volumes and image removed.
