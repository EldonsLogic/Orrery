# ADR-0110: Staff change apply recovery (amends ADR-0085's apply paragraph)

Status: Proposed
Owner: eldon
Approved by: pending

## Context
ADR-0085 (Accepted) says an approved staff link, unlink or founder change is claimed (pending to applying), written, then marked applied, and on failure reverts to pending. PLT-048 (PR #636, review by Eldon on 2026-12-09) found that this flow can strand a request in `applying` (store failure or process stop) and can leave a change live but unmarked. Accepted ADRs are not edited, so this record amends that paragraph.

## Decision
1. One write. The staff field change (the founder flag, or both sides of a link) and the change row's move from `applying` to `applied` are one transaction. A request still `applying` was never applied; an applied one is never applied again, even after a later unlink or un-found.
2. Claim. A claim records the approver, the time and a random claim id. Every later write on the change row compares the claim (status and claim id), so a late write from an older claim, even in the same second, writes nothing.
3. Lease. An `applying` request whose claim is older than the lease (60 s, a placeholder to be set from measured apply times) is reclaimed by the next approver, audited `staff.change.reclaimed`. Every approver check runs again. An `applying` row with no claim time is never reclaimed; it expires. `applied` is terminal in the repository.
4. Outcomes after an apply error. The approver first hands the request back (`applying` with this claim to `pending`). If that succeeds, nothing was applied: `staff.change.apply_failed` (deny). If not, it re-reads: if its own write committed, `staff.change.applied_late` and the founder notice, no deny. If neither is known, `staff.change.apply_outcome_unknown` (not a deny) and the caller gets IDN-074; the next approve call settles it (applied_late and the notice, once, through a `notice_pending` flag cleared by compare-and-set) or reclaims it after the lease. An interrupt or shutdown signal after a committed write is recorded and notified, then let through.
5. Rows read by the caller. `put_staff`, `put_staff_audited` and `put_staff_pair` compare against the rows the caller read, so no unrestricted field (`verified_channels`) is last writer wins. The staff factor flag is derived on every write try; a real store derives it inside the write's transaction.
6. Real store. The apply transaction must also re-check the last-founder and human-kind rules (the in-memory service checks them under a process lock) and hold the row lock ADR-0085 already requires.

## Alternatives rejected
- Revert to pending only (ADR-0085 as written): strands a request when the store is down for the revert, and cannot tell a lost reply from a failure.
- A separate "applied but unmarked" state reclaimed later: re-applying it after a later unlink or un-found would resurrect the change.
- Treat an unknown outcome as a failure: a live change would carry a deny and no founder notice.

## Consequences
- Audit actions: `reclaimed`, `applied_late`, `apply_outcome_unknown` added; `applied_unmarked` is gone. New code IDN-074 with plain public text.
- The gateway (PLT-051, partner lane) shows `public_text("IDN-074")`.
- A sweep that settles `notice_pending` rows without waiting for an approve call is not built; an approve call settles them.
- Plan: PLT-048. Tier 3.

## Supersedes
none (amends the apply paragraph of ADR-0085, item 15 wording on the apply, revert and stale approver).
