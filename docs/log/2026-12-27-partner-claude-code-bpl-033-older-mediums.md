# Session log: bpl-033-older-mediums

Date: 2026-12-27
Author: partner
Tool and model: claude-code, author model Claude Opus 5.5 (committed by the coordinator, Claude Opus 5.6)
Plan IDs: BPL-033

## Summary
A new small pull request on top of #1127. It closes three older Mediums that hold the stack: M2 of #1115 (a plan takes over a report the direct report endpoint made), N1 of #1118 (two Blueprint ids the engine names as one type get round the field rule check) and N4 of #1118 (a quarantined ruled field stays readable). It also closes the test gaps and wordings FC1 to FC5, S1 and S2 of #1115.

## Files touched
- `adapter/frappe_backend.py`: `_role_grants` drops a hide the engine adapter added (`_quarantinedHides`) when the type no longer holds that field; `_report_ours` and `_unfinished_switch` count only ids of the adapter's shape (`adapter_made`); `_named_by_direct_door` (a deleted report that a direct deployment names, applied or undone, is not made again: `report_changed`); `visibility_gaps` matches a grant by the engine's type name; the `_disable_refusal` docstring (FC4).
- `adapter/engine.py`: `_refuse_aliases` and `_named_entities` (N1, `definition_conflict` at plan); `_quarantined_rules` and `_engine_role_step` (N4: the role the engine gets hides each quarantined ruled field on its type that the rule does not list it for, at readiness, the forward write, rollback and compensation; the record keeps the role as written).
- `adapter/README.md`, `docs/runbooks/adapter-recovery-required.md` (S2 and the M2 lines).
- Tests: new `test_bpl_033_older_mediums.py` (32 tests), named in `tests.yml`.

## Decisions
- M2, strict answer: a report the direct endpoint made is refused for every plan write (`protected_subject`, report reason `protected_subject`), and once a person deleted it a plan does not make it again while an applied or undone direct row names it (`report_changed`). A site where a plan already took a direct report before this keeps it a plan's report (an adapter row names it; ADR-0161: plan-only).
- N1: refuse a pair the plan newly makes, on every step that names one of the two; a pair a site already holds both of is not refused (no site is stuck), and there `visibility_gaps` matches a grant by the engine's type.
- N4: not a refusal. A refusal would reject every valid Blueprint that deletes a ruled field while an outside role reads the type (the validator, BP-REF-001, makes the hide go with the field). Instead the engine is given the hide, also for a grant with no `hiddenFields`; an added hide whose field is gone from the type is dropped, so no role loses a whole type for good. The way out for a site written before this: a plan that writes the role again.
- The direct-door read goes through every applied or undone row of the site with no field name: one unreadable row refuses every new report of the site (fail closed, the family of L4 of #1115).

## Evidence
- Offline, the five engine test groups: 568, 1617, 202, 942 and 667 passed, 2 failed; the adapter conformance suites 385 and 385 passed; docs, hygiene and compile checks clean. The two failures are existing tests outside this change's paths, each needing one line (`test_bpl_033_slice4_fix1.py` plants `dep_rep_1` as a plan's id; `test_bpl_033_unenforced_settings.py` expected only the role step blocked where N1 now blocks the alias step too); both pass with that line on a scratch copy.
- 18 breakages of the new guards and 5 of the #1115 guards (FC1, FC5): each red in the new test file.
- Third ways tried, none open: a field alias (`secret_` for `secret`), a restore without the hide, a rollback with a hand-made inverse, an entity quarantine, an alias through a quarantined id, a child-table path (not buildable on this backend).

## Tokens or cost
Unknown. Advisor calls: 2.
