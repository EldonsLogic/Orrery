# ADR-0161: Who may change or undo a report through the direct endpoints

Status: Proposed
Owner: partner
Approved by: pending (Tier 3; RULES 42 security review and Eldon's ADR-0031 line-by-line of the PR that brings it; the partner confirms or changes items 4 and 5 in the morning)

## Context
The engine app has two direct report doors besides the adapter's plan path: `apply_report_change` (make or change a
Report Builder report) and `revert_configuration_change` (undo a deployment). Until now their rule stood only in review
answers: Eldon's line-by-line of PR #979 (M3: the revert endpoint must not take back an adapter's change; M4: the report
endpoint must not write over a report it did not make) and Q-960 (a person's hand change of our report: stop and say
so; the owner chooses; partner option 1 on #966; Eldon's review table on #1042 records that both founders have answered it). PR #1042 built most of that. The
review of #1042 (Eldon's table, items 4 and question 2) found two gaps: a new report whose definition names another
record type than the call slips past the hold on that type, and the direct endpoint still changes a report the adapter
made, without the approval its plan asks for. Its question 1 asked where the rule is written down: here.

## Decision
1. **Who may call.** Both doors are whitelisted engine methods, reachable only through the engine's route guard with
   the internal token (`route_guard.py`, `X-Internal-Token`). Inside the engine the caller's roles come only from the
   signed-in session, never from the request (`_resolve_caller_roles`, CE-SEC-001). The report door needs one of
   System Manager, Finance Director, Operations Director, Sales Manager (`AUTHORIZED_REPORT_DEPLOYMENT_ROLES`, and
   `AUTHORIZED_REPORT_ROLES` in the report engine); the undo door needs one of the same four
   (`AUTHORIZED_ROLLBACK_ROLES`). Whether Sales Manager stays is Q-962, open; this record does not change it.
2. **Which reports the report door may touch.** A new report, or an existing report that is ours: made by a report
   deployment of this site under exactly that name, a non-standard Report Builder report in module "Change Engine"
   (`report_owned_here`); on exactly the call's record type; still what our newest deployment of it left there
   (`report_differs_from_last_write`, Q-960 option 1); and named by no applied deployment the adapter made.
3. **Which deployments the undo door may take back.** Only an applied deployment that the direct doors made (never an
   id of the adapter's shape or a field order record: `adapter_rollback_only`, #979 M3, Eldon's option 1 of
   2026-12-24), whose report is still the row it wrote, with no later applied deployment of the same report, on the
   deployment's own record type for the report it wrote and for the earlier version it puts back.
4. **Record type (#1042 review, item 4).** The report door refuses a definition whose `ref_doctype` differs from the call's
   `doctype` before any lock or intent, for a new report as for an existing one (`report_other_record_type`, stage
   `VALIDATE`). The undo door refuses, before its hold, a report its deployment wrote on another record type, or whose
   earlier version is on another type, with the same code. Reason: the locks and the hold check cover the call's
   `doctype` only. For the call and its undo of a report written on another type: Coordinator's choice under the partner's delegation (2026-12-25): yes, the stricter option. The partner confirms or changes it in the morning. Eldon's side: the recommended option, on Eldon's general word.
   The refusal of an undo whose earlier version is on another type is the author's proposal (Claude Opus 5.5), not
   part of that choice: #979 M2 asked to lock and check that type too; refusing is stricter and needs no second lock.
   Both founders decide it in the review of this record.
5. **Reports the adapter made or changed (#1042 review, question 2).** The report door refuses an existing report that any
   applied deployment with an adapter id names (`report_plan_only`; the id is read from the audit row's id column,
   not from its outcome). The text tells the person to change it through a new plan and its approval and names no
   stored value. The undo of an adapter's change stays refused (`adapter_rollback_only`), and the undo of our older
   change over a later adapter change is refused (`report_changed` or `report_newer_deployment`). The undo of an older
   direct change of an adapter's report (made before this record) is accepted: it writes back what stood before that
   change, which is the adapter's version only when nothing else changed the report in between. Coordinator's choice under the partner's delegation (2026-12-25): yes, the stricter option. The partner confirms or changes it in the morning. Eldon's side: the recommended option, on Eldon's general word.
6. **Order and failure.** Report door: definition type, then (under the locks) the adapter check, ownership, the
   stored type, the compare with our last write, the locked re-read just before the write. Every refusal but the
   last comes before any intent; the locked re-read comes after the intent and ends `FAILED_CLEAN` with nothing
   written (`report_changed`, `report_reread_failed`). Undo door: role, adapter id, hold, the report checks below,
   then its own hold before the first write. Every code and text is fixed and names no stored value. A failed or missing read
   of the deployment records refuses (`engine_unavailable`); only an exact "no" from the adapter check, and an exact
   "ours" from the ownership check, let a call go on.

| Code | Door | Means |
|---|---|---|
| `report_other_record_type` | both | another record type than the call or the deployment |
| `report_plan_only` | report | the adapter made or changed it; use a plan |
| `report_not_ours` | report | a report of that name we did not make |
| `report_changed` | both | changed since our last write |
| `report_unverifiable` | both | our last write recorded nothing to compare |
| `report_newer_deployment` | undo | a later applied deployment of the report |
| `adapter_rollback_only` | undo | an adapter deployment |
| `report_reread_failed` | report | the locked re-read before the write failed (FAILED_CLEAN) |
| `report_role_missing`, `report_link_missing` | undo | a reader role or a link of the earlier version is gone |
| `invalid_deployment_id` | both | a caller-picked id of the adapter's shape |
| `not_revertible`, `recovery_hold` | undo | not applied, or a hold on the deployment or its type |
| `engine_unavailable` | both | the records could not be read |

## Alternatives rejected
- Let the report door change an adapter report and record it: the plan's approval and the owner's export would no
  longer say what the report is.
- Lock and check both record types instead of refusing a move: more code under the locks for a case no honest direct
  call needs; a report on another type is made under a new name.
- Accept a report whose only difference from our last write is a field an engine upgrade added: a person could set
  that new field and it would be written over (fails open).

## Consequences
- Not covered: #979 M1 (a revert whose write failed keeps the type blocked; next slice, own security read); #979 M2's
  second half (a later deployment of the report that is held, or on another type and unfinished, is not counted by
  the undo); #979 Low 16's second half (a record that says there was a report but lost its copy is undone as a new
  report and switches the report off, where `report_unverifiable` was asked); the disabling undo's write takes no row
  lock; a report the adapter made that was deleted by hand can be made again under that name by the report door (the
  adapter check runs only when the report exists, because the offline audit-table fakes of other test files model no
  such query); the adapter's
  own `_report_ours` counts any applied `dep_rep_` row, the report door's own ids included, so a plan can still change
  a report the report door made; the texts are English only until a screen shows them; Q-962.
- After an engine upgrade that adds a field to the report record, every direct change and undo of an older report
  answers `report_changed` for good; the way out is a new report under a new name (runbook adapter-recovery-required).
- Plan row BPL-033 (no new row).

## Supersedes
none
