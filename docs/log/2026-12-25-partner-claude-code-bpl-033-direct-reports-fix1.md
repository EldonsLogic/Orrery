# Session log: bpl-033-direct-reports-fix1

Date: 2026-12-25
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation sub-agent; committed by the coordinator, Claude Opus 5.6)
Plan IDs: BPL-033

## Summary
Fix round 1 of #1064 (review round 1: Medium 1, Lows 1 to 7). Goal: "no way is left to make or change, through the
direct door, a report the plan made, and the record says exactly what the code does." The report door now asks the
adapter-deployment lookup for a new name too (a plan's report a person deleted or renamed away is refused,
`report_plan_only`), asks with the stored name, and refuses an answer that is not exactly yes or no as unreadable. The
lookup also counts held adapter rows whose stored outcome names the report, passes over held rows it cannot read, and
folds letter case and outer spaces. ADR-0161, the runbook's report lines and two README sentences now say what the code
does.

## Files touched
- `guarded_apply/report_engine.py`: the adapter check runs for new names; stored name; exact True/False.
- `api/endpoints.py` (`report_named_by_adapter` only): `PREPARED`/`RECOVERY_REQUIRED` rows, case and outer spaces folded.
- `tests/test_bpl_033_direct_reports.py`: deleted and renamed plan report, retryable failed lookup, stored name, None/0/1,
  two adapter rows (Low 4), held rows (SQL fake and in-memory).
- `tests/test_ce_sec_008_deploy_path_durability.py`: the audit fake models the lookup query (no assertion changed).
- ADR-0161 (Proposed), runbook adapter-recovery-required (report lines), adapter README (lines 166-167, 175-176).

## Decisions
- Low 1 answered in the ADR, `ROLLED_BACK` adapter rows not counted: such a row comes only from a direct undo older than
  #979 M3 (the adapter's own rollback, read from the code and the runbook, not run, leaves an adapter row `APPLIED`);
  counting it would refuse our own report that undo put back. Today the direct door can still change that report.
- Low 2: `PREPARED` rows store no outcome and `mark_recovery_required` rows no name, so they cannot name the report;
  gap written in the ADR. Held report rows from a failed apply or finalization keep the name and now count.
- Residual written in the ADR as "must be closed before anything calls the report door": the engine's name collation
  may join more spellings than case and outer spaces (UNVERIFIED).

- Addition: Eldon's side's "Lows" of 2026-12-25 00:45Z on #1064 taken in (ADR-0161 item 6 hold, no "morning", item 4 source, Q-960 links to #966, runbook `written_report` sentence; Q-960 for the plan path is a later slice).

## Tokens or cost
Unknown.

## Next step
Round 2 fix-check of #1064 (same reviewer model); then the rest of BPL-033 as listed in the PR body.
