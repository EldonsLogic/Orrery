# Session log: bpl-033-slice-4

Date: 2026-12-24
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-033

## Summary
BPL-033 slice 4 on top of PR #953's head (33223bd7): a clean "no" from the engine at a property setter or report write now compensates instead of locking the site; "only ours" for new report ids, `entity.quarantine` and the option steps; a locked re-read before the report write (`report_changed`); the #953 fix check's open points 1 to 4 (one-id rule for locations, entities, fields and relations and the stored inverse, Blueprint id pattern, a non-numeric total-row flag); a refused new type is clean when nothing stayed; `onDelete` other than restrict refused; runbook cases. Built by one builder session, no subagents, no git writes.

## Files touched
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: per-step write marker on the deployment adapter; `_clean_refusal` (verified `FAILED_CLEAN` only); `_report_ours`; `report_fingerprint`; `named_subject_conflict` extended (locations by definition, entity add and quarantine, Blueprint id pattern); `field_subject_conflict` on execute and the stored inverse; `_type_refusal` (rollback, then DocType row and uncached table read); `onDelete` refusal; location writes by pointer id; `_entity_fields_to_hide` at readiness and execute; option steps ask `_adapter_placed`; total-row compare as text.
- apps/engine/change_engine/change_engine/adapter/engine.py: the stored inverse is held to the one-id rule at plan.
- apps/engine/change_engine/change_engine/adapter/simulated_frappe.py: the audit read `_report_ours` runs; `get_value` takes `for_update`.
- apps/engine/change_engine/change_engine/guarded_apply/report_engine.py: locked re-read before Step 7; refused clean and finalized when the row changed.
- apps/engine/change_engine/change_engine/adapter/README.md, docs/runbooks/adapter-recovery-required.md: true for this head.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_slice4_clean_refusal.py (new, 23 tests) and its line in .github/workflows/tests.yml.

## Decisions
- Workflow refusals and raw writes (warehouse, settings, role) stay fail closed: the engine may commit a schema change for a workflow's state field before it refuses, and the simulator's rollback proves nothing.
- A location step is written and undone by its pointer id; only its definition must agree (a SEC-022 test fixture uses another `subject.id`).
- Refusal reason for a changed or hand-made report is `protected_subject` (no new contract code).
- Not decided (Eldon): refusing the unwritten new-field parts blocks the trading template; card in the result.

## Tests
Every offline test file that uses field, option, entity, report, workflow, role or location steps (30 files, the BPL-033, SEC-022, BPL-031 and BPL-027 offline ones among them): 999 passed, 10 skipped (bench only). New file 23 passed. 26 one-line breaks of the new checks in a scratch copy, all caught (copy deleted).

## Tokens or cost
Unknown.

## Next step
S4b (see the result): plan and readiness report "only ours" check, item 2 after Eldon's answer, owner sentences once an i18n home for refusal codes exists, BPL-027 test_09 on the bench.

## Fix round 1 of #966 (Claude Opus 5.5, 2 advisor calls)
- Review items 1 to 10 answered: a failed, timed-out or deadlocked re-read before the report write gets its own disposition (`REPORT_REREAD_FAILED`, `engine_unavailable`, clean unless the step made the type); the two `modified` values compared as times; a failed Step 5 read (under the locks) is never "no report"; the engine's report row stored with its times as text (its datetimes broke the JSON outcome once `modified` was set); field and parent ids full-matched; the `except TypeError` fallbacks gone (CI needs the `ci_engine_fake` change below); the refused type's cache cleared; README, runbook and PR text name every part read past and the "only ours" limits.
- New test file `test_bpl_033_slice4_fix1.py` (17 tests) for the review's surviving mutants; 22 one-line breaks in a scratch copy (deleted): 21 caught, 1 equivalent (the inverse-list check sits behind the request schema).
- Needed outside the PR's file list, not made: `tests/ci_engine_fake.py` `get_value` must take `for_update` (two lines); without it 5 BPL-027, slice-1 and SEC-022 tests fail since the fallback went. Sibling run with it applied: 928 passed, 24 skipped.
- UNVERIFIED on the engine: the two `modified` reads, and the locking read of a missing report (bench builder's run).
