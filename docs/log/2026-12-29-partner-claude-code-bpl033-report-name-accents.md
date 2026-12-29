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
