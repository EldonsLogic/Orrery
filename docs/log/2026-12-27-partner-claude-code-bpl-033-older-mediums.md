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

## Fix round 1 (2026-12-27T22:21Z to 22:29Z, the read of 84128bef6)
Author model Claude Opus 5.5 (high effort); security task. Closes M1, L2, L3 and L4 of the read; L1 is its own row.
- M1 (Medium): a failed plan (or a failed rollback) that restores a ruled field or a put-aside entity with one, or adds a ruled field for the first time, no longer leaves a role reading it. The compensation takes its hides from the fields put aside before the run, the ruled fields the run added and the site at each undo (`engine.py` `_compensate`); a field the run itself put aside comes back live and gets no added hide. When the run fails before its role steps, `_rehide_added` writes the record's roles on that type again on the engine alone with the hide. Windows of the same cause found open on 84128bef6 and closed: a failed rollback that restores the field; a restored entity. Checked and not open: a first-time `entity.add` with a new role; a restore that fails before its role step. Side effect said openly: such roles lose create and update on that type while the record shows them (code before this did the same at the next plan that wrote the role).
- L2: one runbook bullet for the unreadable audit row that refuses every new report, and one sentence in case A for a failed change that added a ruled field.
- L3: the three missing tests; each turns red when its guard is removed.
- L4: a first-time `field.add` of a ruled field named like a native level-0 field (or one the contract keeps on another record) is refused at plan (`unsupported_value_type`); README names what is not refused.
- ADR-0161: the sentence on `_report_ours` now says what was before and what is now.
- Tests: the touched test file 42 passed (10 new); the BPL-033 CI step as CI runs it 664 passed; SEC-022/BPL-032/BPL-068 step 195; trading fixture step 127; the adapter conformance suites 385 and 385; the five engine groups 568, 1617, 202, 942 and 679 passed, none failed. 11 breakages of the new guards: 9 red, 2 green (the start-of-run list, covered by the added-fields list; a skip that only saves writes).
- Advisor calls: 2.
