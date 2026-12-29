# Session log: bpl033-report-name-accents

Date: 2026-12-29
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: BPL-033

## Summary
Closed the report-name gap of ADR-0161 "Not covered" (accents): every compare where "the same report" refuses now also
asks the engine's store with its report name column's collation, so our answer is never narrower than the store's.

## Files touched
- apps/engine/change_engine/change_engine/guarded_apply/report_engine.py: `report_name_fold`, `same_report_names`
  (reads the collation of the report name column from information_schema, asks the store once per 100 names, a store
  that cannot be asked counts as the same report); the door's `report_not_ours` answer names both spellings when the
  stored report is held under another spelling, and so does `report_plan_only`.
- apps/engine/change_engine/change_engine/api/endpoints.py: only the name compares of `report_named_by_adapter` and
  `later_report_deployments` (coordinator 378 allowed this file for these two places, 2026-12-29).
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: the name compare of `_named_by_direct_door`.
- apps/engine/change_engine/change_engine/adapter/simulated_frappe.py: Report lookups and inserts compare as the
  store does (by the fold); the store's collation read and compare are answered.
- tests: test_23 of the real-bench class proves the gap closed (it pinned it before); new unit tests in
  test_bpl_033_direct_reports.py and test_bpl_033_plan_hand_changed_report.py (a site that already holds both
  spellings); the fake store of test_bpl_033_slice5a_report_revert.py answers the compare.
- docs/decisions/ADR-0161: a dated note in "Not covered".

## Decisions
- The store decides (option a), joined with the fold we had (letter case and outer spaces). Measured on the pinned
  mariadb:11.4 image with the bench's my.cnf: the column is `utf8mb4_unicode_ci`; a Python fold cannot be as wide (all
  characters outside the basic plane count as one there, and about 3,500 other characters fold in ways no simple rule
  copies). The wider Python fold (`report_name_fold`) is used only where there is no store (the in-memory adapter, the
  simulated store); with a store it is never used, so names the store keeps apart (Arabic letter forms, for example)
  are never refused as one.
- Still exact, by direction or scope: `report_differs_from_last_write` (endpoints.py) and `_switch_record_refusal`
  (frappe_backend.py) pick the deciding deployment row by the exact stored name; coordinator decision in the result.
- Compares where "the same" lets us write (`report_owned_here`, `_report_ours`, the door's stored-name check) stay
  exact: widening them would let us claim a person's report spelled otherwise.

## Tokens or cost
Unknown.

## Next step
BPL-033: the coordinator decides the open points in the result file (a company that already holds a door report
under another spelling of a plan report: neither door nor plan can change it).

## Fix round 1
Review round 1 of #1167 (Claude Sonnet 5.5): six Low, no Blocker, High or Medium. Builder: Claude Opus 5.5, effort
high as configured; advisor called twice. Base of the round: c0afd23.
- L1: `report_differs_from_last_write` still picks the deciding row by the exact stored name, but a newer row (applied,
  or undone by a switch-off) naming another spelling the store counts as the same report makes the answer "changed",
  also when the older row recorded nothing to compare; a store that cannot be asked there raises (the door and the plan
  answer `engine_unavailable`). The review's sequence (two spellings, a person's re-made report) is refused on the
  simulated store, and so is it with a store that cannot compare names (`engine_unavailable`). The plan twin
  (`_switch_record_refusal`) is, by reasoning, reached only through rows from before this pull request; the same change
  closes it (test through `_disable_refusal`, with such a row planted). With the store down, a company with one
  spelling and later deployments of other reports now gets `engine_unavailable` on changing an existing report (the
  refusing side; kept by the coordinator, answer 2).
- L2: `_named_by_direct_door` takes the store as a required argument; a plan-path test with a sign only the store
  passes over (U+06DE) fails when the store is not handed.
- L3: `same_report_names` also asks the store with the names as they are when either has outer spaces.
- L4: the door's plan check and the undo say that the names could not be compared when the store could not be asked
  (same codes, `report_plan_only` and `report_newer_deployment`); `later_report_deployments` sets and resets that mark
  as `report_named_by_adapter` does (it still counts every later row). The undo's text is in rollback_engine.py
  (`_report_restore_refusal` only), added to this round's paths by the coordinator (answer 1).
- Coordinator's answers (fix round 1): 1. the undo's text now; 2. a one-spelling company while the store cannot
  answer keeps the refusal (`engine_unavailable`), as built; 3. the plan path's wording with the store down stays;
  4. L5 keeps its 14 lines.
- L5: the simulated store reads the undo's own time and its later rows, and its `get_doc` accepts `for_update` (13
  lines added, 1 changed); the undo of a new report runs there end to end. An undo that puts an earlier version back
  still stops there (`engine_unavailable`, a field description the simulated store lacks): not pursued.
- L6: a test pins the exact name of the deciding row; the ADR-0161 note and the code comment say what is built.
- Mutations: 13 run, 13 killed. Full offline engine suite: the same 2 failures and 201 errors (real-bench files, the
  production guard) as at c0afd23, none in a changed file; real bench not run here.
