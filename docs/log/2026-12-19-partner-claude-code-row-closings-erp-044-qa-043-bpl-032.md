# Session log: row-closings-erp-044-qa-043-bpl-032

Date: 2026-12-19
Author: partner
Tool and model: claude-code / sonnet-5.5
Plan IDs: ERP-044,QA-043,BPL-032,QA-044,BPL-089,SEC-021,CMP-043,ERP-019

## Summary
Documents only: closed ERP-044, QA-043 and BPL-032 on the partner's decision, added the two rows that carry what is left (QA-044, BPL-089), and added two owed notes (SEC-021, CMP-043).

This log is also the evidence record for the three closings (ADR-0102 item 8).

## Approval
The partner, verbatim, 2026-12-19 13:53Z, in T3 thread 62f262d5: "1. A
2. A
3. A
4. A"

Cards 2, 3 and 4 are the three closings: 2 = ERP-044, 3 = QA-043, 4 = BPL-032. Card 3 replaces the partner's earlier answer on #654 (the unregistered packages had no owner and the check stayed red): the gap now has an owner and a row.

This is also the lane founder's request for exactly two new rows (RULES 53): QA-044 and BPL-089.

The partner's decision on SEC-021, verbatim, 2026-12-19 13:17Z: "1. B / 2. A / 3. B". Recorded in the row: the System Health Report waiting-job counts are accepted in writing, relying on the guard, and the upstream `any_job_pending` report is not filed. Only the waiting-job counts are covered.

## Evidence
Merge states and reviews read with `gh` on 2026-12-19.
- ERP-044: #696 (merged 2026-12-10, Eldon approved at head 000e81fc) and #833 (merged 2026-12-18, Eldon approved at head 9507eec7). The two findings left open by the 2026-12-10 log are the ones #833 fixed. Kept as a row note: a replayed pre-rename apply outcome may pair the new name with an old `exportHash`.
- QA-043: #654 (merged 2026-12-10, Eldon approved at head 5ab3b6be, with the RULES 42 security review). Scheduled run 49412873808 on main (2026-12-14) failed, as designed, on missing licence-register rows: 158 distinct pip package versions over the two images. Every problem line read says a register row is missing. Not a security or tax defect; the compliance gap moves to QA-044.
- BPL-032: grants #235, #252, #258, #261, #262, #273, #274, #280 (merged, Eldon approved at the merged head); #281 and #444 (merged; Eldon's approval is on an earlier commit than the merged head); test_06 passes on the bench in CI since #663 (approved at head). Masked grants fail closed (`rule_flags` in `adapter/mapping.py` gives no create or write when a grant has hidden or read-only fields), so no security defect leaves with the row. Hidden fields on child records stay with BPL-068 (`doing`).

## Where the task text did not match main
- The id BPL-088 is used already (folded into BPL-030), so the per-field row is BPL-089.
- The task expected a test_06 `expectedFailure` tripwire to flip in the new row. None is left on main for per-field read-only (the only `expectedFailure` mention under `apps/engine/` is in the SEC-004 live suite), so BPL-089 says test_06 is extended, failing first.

## Rows checked and left unchanged
- BPL-069 keeps Depends BPL-032 (now done; BPL-089 depends on BPL-069, so no cycle). Its text does not name the old row.
- BPL-027 stays `doing`. Its wait on BPL-032 was the clause in the BPL-032 row, now replaced; the same clause in the BPL-033 row stays.

## Added by the coordinator from Eldon's reviews of 2026-12-19
- SEC-021 (#857 review, M1 and L4): the row now also says why the upstream report is not filed.
- ERP-019 (#858 review, Low): the known limit on copied Hijri dates is now in the row, as the #858 description says.

## Files touched
- docs/PLAN.md: ERP-044, QA-043, BPL-032, SEC-021, CMP-043, ERP-019 edited; QA-044 and BPL-089 added.
- this log.

## Decisions
- No new ADR. The partner's decisions are quoted above.

## Delegated task
The coordinator dispatched this edit to a Claude Sonnet 5.5 sub-agent: documents only, paths docs/PLAN.md and this log, no git writes or GitHub posts. Result: done; commit and PR are the coordinator's.

## Tokens or cost
Unknown.

## Next step
Coordinator commits and opens the Tier 1 PR. Then BPL-033 (holds BPL-027), the ADR-0051 item 9 amendment before BPL-089, and QA-044 before launch.
