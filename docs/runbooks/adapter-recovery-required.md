# Runbook: clear `recovery_required` on a tenant site

Status: draft (ERP-026)
Owner: partner

## Purpose
An apply or rollback that dies, loses its lease, or cannot undo its own steps ends `recovery_required` ([ADR-0041](../decisions/ADR-0041-durable-adapter-state-on-tenant-database.md), [ADR-0028](../decisions/ADR-0028-recoverable-journaled-change-apply.md), [engine adapter contract](../../contracts/engine-adapter.md) 5.6). The site is then blocked: every later `apply` and `rollback` is refused in `inspect` with `recovery_required` until a human resolves it. In production the test hooks are refused, so this runbook is the only way back to `ready`. Do not clear the state on a guess: a wrong clear lets a second apply run on top of a half-applied site.

## Preconditions
- Two people: one runs the steps, the other confirms the comparison in step 4 before step 6. Neither guesses.
- Access to the tenant's own database (adapter state lives beside the tenant data) and to `export_config` for that tenant.
- Know the tenant id and the artifact id from the alert (`blueprint.apply_failed` with `error_code` `recovery_required`).
- Never put customer data in the incident record; use ids and hashes. The record itself lives outside this repo.

## Steps
1. Confirm nothing is running. In the tenant database both queries must return no row for the tenant (a running apply holds the lock; wait for its lease, 3900 s by default, to end and be recovered, never clear around it):
   `SELECT lock_id FROM adapter_sites WHERE tenant_id = :t AND lock_id IS NOT NULL;`
   `SELECT operation, idempotency_key FROM adapter_idempotency WHERE tenant_id = :t AND status = 'in_progress';`
   A `BaseException` or a failed finalize transaction can leave the lock held until the lease expires, so let a healthy adapter recover the expired operation at startup, confirm both queries return no rows, and follow the remaining steps to clear `recovery_required`.
2. Read what happened (read only): `SELECT state, applied_json FROM adapter_sites WHERE tenant_id = :t;`, the stored outcome of the failed key in `adapter_idempotency` (`outcome_json`: `stages`, `steps`, `error.stage`), the rows of `adapter_execution_journal` for the artifact (phase `execute` or `compensate`, per step), and the `adapter_events` rows for the tenant. This tells you which steps ran.
3. Take the live configuration from the engine with `export_config` (read only) and its hash. Take the base revision (`applied_json`) and the artifact's target revision from the plan.
4. Compare, and have the second person confirm. Exactly one case holds:
   - **A. Live equals base** (no step took effect, or compensation finished): safe to clear (step 6), then re-run the change with a new idempotency key.
   - **B. Live equals target** (every step ran, only the outcome was lost): the adapter record still says base, so a re-run would execute the steps against the engine a second time. UNVERIFIED that the engine accepts that for every step kind. Do not re-run; treat it as C and return to base first.
   - **C. Anything else** (a partial state, or B): do not clear. Return the engine to base by hand with the artifact's stored inverse (for an initial build, quarantine what it created, contract 5.6.2), or restore the tenant database from the last backup (keys, journal and data come back together, ADR-0041 Restore); then compare again until it is A.
   Two known partial states (BPL-033), checked in the same way before anything is cleared:
   - **Field left with no APPLIED row** (a crash, or a creation time that could not be read, after the engine created the field): a retry, `field.quarantine` and `entity.quarantine` answer `protected_subject` for good, because the adapter can no longer prove the field is its own. Check that the Custom Field exists and that no `dep_cf_` row for it in `tabChange Engine Audit` is `APPLIED`; delete that Custom Field on the engine by hand (or restore the backup), then apply again.
   - **Report left with no APPLIED row** (made by code older than the "only ours" rule, or a crash before its deployment was finalized): a `report.upsert` of it answers `protected_subject` for good, because no `APPLIED` `dep_rep_` row in `tabChange Engine Audit` names it. Check that the report is in module "Change Engine", not standard, and that no `dep_rep_` row naming it is `APPLIED`; then delete that report on the engine by hand (or restore the backup), and apply again.
   - **`stock_on_hand` fix refused or half done.** (a) Rollback of a revision holding the fix is refused: make a new forward change that undoes its other steps; the report keeps its entity. (b) The report is already on its new type on the engine while the record holds the old no-entity definition (a crash between the engine write and the record): moving it back by hand is not enough, because its columns name the type and its readers changed. Restore the engine backup taken before that apply, then apply again. (c) Plan says `protected_subject`: a person changed the report on the engine. Undo the hand change, or take the fix out of the change. Any other difference after a restore: restore the backup again.
   - **Report revert held (`REVERT_HELD`) by code older than BPL-033 slice 5 A.** A revert through `revert_configuration_change` of a deployment that changed an existing report always failed at the engine's stale-save check and held the report's type. Compare the report on the engine with the deployment's `baseline_snapshot.previous_report_data`; if a person changed it since, keep their version and record that. This hold sits on the engine's audit row, not in `adapter_sites`, so step 6 does not clear it, and no tool clears it yet (the locked recovery path, CE-SEC-009): do not edit the audit row by hand; put both versions in the incident record and ask the engine owner. From slice 5 A on, a report changed since our write is refused (`report_changed`) with no hold: undo the hand change, or leave the deployment applied.
   - **Field order write held (a `dep_fo_` row in `tabChange Engine Audit` that is not `APPLIED`, BPL-033 slice 5 B).** The type's field order setter (`<type>-main-field_order` in `tabProperty Setter`) may hold the new order or the old one. `revert_configuration_change` refuses a `dep_fo_` deployment (`adapter_rollback_only`) by design. Compare the setter with the value it held before the apply (from the backup or a copy of the setter row taken before the apply; a held row may not carry it in its stored outcome): if they match, nothing was written; otherwise put that value back by hand with the second person (or restore the backup). The hold on the audit row is cleared the same way as a report revert hold above: ask the engine owner, never edit the row by hand.
   Not a recovery case (BPL-033 slice 5 B): a plan that refuses a field add with `definition_conflict` because a person saved the form layout (a field order setter the adapter did not write, a layout reset after ours, or an "insert after" set by hand on one of our fields). Nothing was written. Keep the person's layout and leave the field out of the change. If the adapter never wrote a field order on that type (no `APPLIED` `dep_fo_` row for it), the owner may instead reset the layout on the engine and apply again. Once the adapter has written one, a reset is refused too (it cannot tell a reset from a lost write); no tool clears that yet: ask the engine owner. The adapter never overwrites a person's layout.
   Not a recovery case (BPL-033 slice 4): when the engine refuses a write cleanly (it reads back as before, for example every property setter of a type that holds a hand-made field with a default the engine refuses), the apply ends `compensated` and the site stays `ready`; fix the cause (here the hand-made field) and apply again. A report the engine holds under the new report's id that the adapter did not make, or a report changed between the adapter's read and its write, is refused with `protected_subject` and left as it is. A report that could not be read again just before the write (a failed, timed-out or deadlocked read) is no hand change: the step ends `engine_unavailable` and the apply is compensated; apply again.
5. Do not delete or edit the failed key's row in `adapter_idempotency`. It must keep replaying `recovery_required` so a retry of that key can never run the steps again.
6. Clear the state in one statement, only if the lock is still free:
   `UPDATE adapter_sites SET state = 'ready' WHERE tenant_id = :t AND state = 'recovery_required' AND lock_id IS NULL;`
   It must change exactly one row. Paste the statement, the rows changed, and the export hashes into the incident record.
7. Re-run the change (case A) through the control plane with a new idempotency key and a fresh plan token.

## Verification
- `site_status` returns `ready` with `lockedBy` empty and `applied` equal to the intended revision.
- `export_config` hash equals the target hash (after step 7) or the base hash (if the change was abandoned).
- The execution journal shows no step run twice for the new artifact: `adapter_execution_journal` has one `execute` row per step.

## Rollback
Step 6 is undone by `UPDATE adapter_sites SET state = 'recovery_required' WHERE tenant_id = :t AND lock_id IS NULL;`. If step 7 fails again the site ends `recovery_required` again; start over at step 1 and do not retry blindly.

## Who
On-call engineer (partner lane) runs it; the other founder or a second engineer confirms step 4. Every use is logged in the incident record. An audited admin operation to replace the manual `UPDATE` would need a contract change (`contracts/` is Eldon's lane); it is not planned.
