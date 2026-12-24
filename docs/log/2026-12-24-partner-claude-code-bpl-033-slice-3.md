# Session log: bpl-033-slice-3

Date: 2026-12-24
Author: partner
Tool and model: claude-code / claude-opus-5-5 (builder for coordinator 237)
Plan IDs: BPL-033

## Summary
BPL-033 slice 3, stacked on PR #938 (head 72d6231e). Five changes: an older site's `stock_on_hand` report gets its entity in place, and a later failure puts the old binding back; a restore is judged on what it writes (N2 of the #938 fix-check); the simulated engine checks every field of a type, new types included, and a new type with a default the engine refuses has tests (N1); an `entity.add` whose fields are not a list of objects is refused on execute too (Low 5 of the #917 review); the #402 undo cases (role, report, workflow after a later refusal) are tested. The README now carries the two sentences N3 and N4 asked for.

## Task trail
- Builder: Claude Opus 5.5, brief c237 (security task, 2 advisor calls). No subagents, no git writes beyond the branch switch the brief names.
- `stock_on_hand` (engine.py, frappe_backend.py): a `report.upsert` with an entity may replace a report the record holds with no entity only when the engine holds that report enabled on Sales Order (`legacy_report_held`, read on the engine at plan and again just before the write in its own engine session; otherwise the step is refused before any write of its own). The journal keeps the record's old definition. Compensation builds the undo from it, whatever the stored inverse holds (another kind, another definition), puts it back on the record and sends the engine the same report named on Sales Order; columns and roles are rebuilt from that definition. The fix's rollback is refused at plan, because it would deploy a report with no entity again. A report that has an entity can never drop it.
- N2 (frappe_backend.py `_default_refusals`): a `field.add`, or a field of an `entity.add`, that the engine still holds is a restore. A restore writes hidden, reqd and read_only, never the default, so it is judged by the engine's own rule (`engine_refuses_default`). An older yes/no "True" (read as 0) is now put back on rollback and on compensation; a held choice default outside the choices is still refused.
- N1 (simulated_frappe.py): the engine model runs the default check on a DocType insert and on every field of the type, as `validate_fields_for_doctype` does. Tests: an own-type `entity.add` with choice default "lead", yes/no "2" or "yes" is refused at plan, readiness and execute; with the adapter's checks off the model refuses the type itself ("yes" left out: the engine stores it and reads 0).
- N3, N4: README sentences on a field left without an `APPLIED` row after a crash, and on a sync file from our own field.
- Low 5 (frappe_backend.py `unbuilt_definition_reason`): fields that are not a list of objects were built in part by execute; now refused there too (readiness already refused them).
- #402 (tests only): a new role, report or workflow is disabled again, and a disabled one comes back row for row, when a later step is refused before it writes (engine rows read back; the disabled rows of new elements stay, by design). Approval steps have no engine write and are refused in production.
- One existing test changed by design: the replace of a legacy report is refused only when the engine does not hold it as the old code left it (now three cases: disabled by hand, moved by hand, gone).

## Files touched
- apps/engine/change_engine/change_engine/adapter/engine.py, frappe_backend.py, simulated_frappe.py, README.md
- apps/engine/change_engine/change_engine/tests/test_bpl_033_nothing_ignored.py, test_bpl_033_slice2_phantom_steps.py (new classes in existing files, so no workflow line is needed)

## Tests
- 5 BPL-033 files, SEC-022 follow-ups 4, 5, 7, both BPL-031 files: 301 passed, 1408 subtests.
- Whole offline engine folder (bench and live files left out): 3237 passed, 65 skipped; test_erp_030_net_total_discount alone (known collection clash): 10 passed, 14 skipped. Conformance: 385 with make_harness, 385 with make_frappe_harness.
- 18 one-line breaks in scratch copies (deleted), all caught. A Low 5 plan test survived its break (the plan blocks that shape for another reason) and was removed.
- check_docs 0 errors, scan_secrets 0, hygiene OK, plan independence OK.

## Decisions
- Builder's choice, for the coordinator and Eldon to confirm: the fix's rollback is refused at plan rather than deploying a report with no entity again. The undo works for compensation only. Alternative: prove the old binding from the `dep_rep_` audit row's baseline snapshot and allow the rollback.

## Tokens or cost
Unknown.

## Next step
BPL-033 slice 4: Eldon's next-slice list from #938; see the PR body and the result file.

## Fix round 1 (review of 1075b29e, after the merge of #938 at 2aabd667)
- H1: one id for every report, workflow and role step (pointer, subject, definition) at plan, readiness and execute (`definition_conflict`); the engine is read for the pointer's report.
- M1: the legacy report is moved in place only when its engine row is exactly what the old code wrote; compared at plan, before the write's first change, and under the report engine's locks (its baseline read, via `_FieldDeploymentAdapter.get_report`). Changed by a person: `protected_subject`, left alone. The separate re-read in its own session is gone.
- M2: the way on for the owner in the README (refused rollback, half-done fix, changed report); runbook case C text in the coordinator's result file.
- L1 (side-effect-free read error), L2 ("inf" reads as 0), L3 (report entity list at readiness and execute), 5b (bare-id test), N4 (a person with engine write rights) done.
- H1 also on entity steps at plan (`subject.id`, `entity.add`'s `definition.id`). Open, named: locations; one code for non-object `fields` at readiness; a report "only ours" rule; a person's save inside the report engine's read and write (needs `report_engine.py`).
- Tests: the ten files 327 passed; 10 more engine files 202 passed. 19 scratch breaks, all caught (one after a test was added). Checks clean.

## Fix round 2 (Eldon's review of 33223bd7, coordinator 248)
- Builder: Claude Opus 5.5, security task, 2 advisor calls. No subagents, no git writes.
- Change 1 (High): `api/endpoints.py` stores an outcome with `json.dumps(outcome, default=str)`. A report or workflow baseline is the engine's `as_dict`, whose `creation` and `modified` are datetimes. Before, rewriting an existing report raised after the write: `recovery_required`, a held intent and no copy of the old report. The simulated engine stamps `creation` and `modified` (datetimes) on Report and Workflow rows once, at insert. With the stamps and without the fix, 8 of the 150 tests of the two slice files failed. New tests: the fix is recorded with the old report's times; a later failure is recorded with both rows; a changed workflow is recorded with the old one. Bench step `test_09` in the BPL-027 class changes the existing `my_orders` report and rolls it back.
- `apply_report` leaving out `creation`, `modified` and `modified_by`: not done, left for the next slice. The stored `modified` is older than the deployment's own write, so on the engine every revert of a deployment that replaced an existing report is refused, held, and blocks its type. That is no worse than before: such deployments already ended held. Dropping the times would let a revert overwrite a person's change, because nothing records what the deployment wrote. A real guard needs `guarded_apply/report_engine.py` and `rollback_engine.py`. The workflow revert only switches workflows on and off and is not affected.
- Change 2 (Medium): the undo of the in-place fix passes the definition the fix wrote (`engine.py`, compensation). `legacy_report_refusal` compares on that definition's type, readers included, before the first write and again under the report engine's locks. A person's change since the fix holds the run (`recovery_required`), and the report stays as the person left it.
- Change 3 (Low): tests for one of two readers taken away, one reader added, and a held yes/no default "2" when the field is put back. The README no longer says "exactly": letter head, prepared report, time limit and script fields are not compared. A `report.upsert` of a report that already has an entity is not compared, so a hand change to it is overwritten.
- Tests: the two slice files 158 passed (150 before). 24 other files with simulated report, workflow or role rows: 859 passed, 10 skipped; BPL-050, SEC-004 85 passed; ERP-030 alone 10 passed, 14 skipped; conformance 385 passed with each harness. 7 one-line breaks in one scratch copy (deleted): all 7 caught. Checks clean.
- Bench (own compose project, torn down with its volumes): the BPL-027 bench class, 11 of 11 passed, `test_09` included. On the real engine `as_dict` holds `creation` and `modified` as datetimes, in the role rows too. Right after a save, the same document's `modified` is text; read again, it is a datetime. A save that carries an older `modified` is refused (`TimestampMismatchError`), which confirms Eldon's note on reverts.
- Next slice, named only: `apply_report` leaving out the times, together with a "changed since" check on revert; the stored inverse and locations under the one-id rule. Item 9 stays with Eldon.
