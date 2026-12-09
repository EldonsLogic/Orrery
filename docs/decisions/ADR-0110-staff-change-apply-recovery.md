# ADR-0110: Staff change apply recovery (amends ADR-0085's apply paragraph)

Status: Proposed
Owner: eldon
Approved by: pending

## Context
ADR-0085 (Accepted) says an approved staff link, unlink or founder change is claimed (pending to applying), written, then marked applied, and on failure reverts to pending. PLT-048 (PR #636, reviews by Eldon on 2026-12-09) found that this flow can strand a request in `applying` (store failure or process stop) and can leave a change live but unmarked. Accepted ADRs are not edited, so this record amends that paragraph.

## Decision
1. One write. The staff field change (the founder flag, or both sides of a link) and the change row's move from `applying` to `applied` are one transaction. That write also sets `notice_pending`. A request still `applying` was never applied; an applied one is never applied again, even after a later unlink or un-found.
2. Claim. A claim records the approver, the time and a random claim id. The apply, the hand-back and the clearing of `notice_pending` compare the claim id, so a late write from an older claim, even in the same second, writes nothing.
3. Lease. An `applying` request whose claim is older than the lease (60 s, a placeholder to be set from measured apply times) is reclaimed by the next approver, audited `staff.change.reclaimed`. Every approver check runs again. An `applying` row with no claim time is never reclaimed; it expires. In the repository an `applied` row is terminal: its only allowed write is `notice_pending` from true to false. `applied` is reached only through the one apply write: `transition_change` never sets it, and `put_change` creates a row and refuses an existing id.
4. Normal path. Inside the apply lock: apply, write the `staff.change.approve` allow (the applied record), send the founder notice, then clear `notice_pending` last. Once the apply has returned, the call writes no deny. If the record cannot be written or the send fails, the flag stays set and the caller gets IDN-074; if the clear fails, the flag stays set and the caller gets success. Either way a later approve call settles it (step 6). If the apply returns "not this claim's row", the row is re-read: applied under this claim (the store retried after a lost reply) finishes the same way; another claim or a pending row is IDN-073; a failed read is `apply_outcome_unknown` and IDN-074.
5. After an apply error. The approver first hands the request back (`applying` with this claim to `pending`).
   - Hand-back succeeded: nothing was applied. `staff.change.apply_failed` (deny) and the original error.
   - Hand-back failed, re-read shows the change applied under this claim (lost reply): settle (step 6) and answer success. An interrupt or shutdown signal is settled the same way, then let through.
   - Hand-back failed, re-read shows another claim or a pending row: this claim wrote nothing. `apply_failed` and IDN-073.
   - Hand-back failed and the re-read failed, or the row is still `applying` under this claim: `staff.change.apply_outcome_unknown` and IDN-074. That record uses decision `allow` with code `IDN-074` (the audit log has only allow and deny, and this is not a deny); readers filter on the action, not on `allow`. The approve call writes no deny.
6. Settle. One durable order: write `staff.change.applied_late` (detail: `approved_by` from the row and `settled_by`), send the founder notice, then clear `notice_pending` last. If the record cannot be written, the send fails or the clear fails, the flag stays set and the caller gets IDN-074; the next call repeats the whole settle. A duplicate notice is possible; a missing notice lasts until the next approve call settles the row. A later approve call on an applied row with `notice_pending` settles it only after the requester, party and same-person checks, then answers IDN-076 (already applied); it writes no `staff.change.approve` allow. An approve call on an applied row with the flag clear answers IDN-076 too. There is no sweep yet: a row is settled by the next approve call. A sweep that settles every row with `notice_pending` set is a go-live condition for the real store (step 9).
7. Same person. The staff-change approver check uses the same rule as the review-queue and feature-flag gates (PLT-047): link groups meet, a shared verified channel, or a linked customer person or that person's verified channel; a lookup failure refuses.
8. Rows read by the caller. `put_staff`, `put_staff_audited` and `put_staff_pair` compare against the rows the caller read, so no unrestricted field (`verified_channels`) is last writer wins. The staff factor flag is derived on every write try; a real store derives it inside the write's transaction.
9. Real store. The apply transaction must also re-check the last-founder and human-kind rules (the in-memory service checks them under a process lock) and hold the row lock ADR-0085 already requires. Before it goes live it needs the settle sweep named in step 6, run with the same record, notify, clear order.

## Alternatives rejected
- Revert to pending only (ADR-0085 as written): strands a request when the store is down for the revert, and cannot tell a lost reply from a failure.
- A separate "applied but unmarked" state reclaimed later: re-applying it after a later unlink or un-found would resurrect the change.
- Treat an unknown outcome as a failure: a live change would carry a deny and no founder notice.
- Clear the flag before recording: a failed record would leave a live change with no applied record and nothing to repeat it.

## Consequences
- Audit actions: `reclaimed`, `applied_late`, `apply_outcome_unknown` added; `applied_unmarked` is gone. New codes IDN-074 (outcome not known, or applied but not yet recorded or announced) and IDN-076 (already applied), each with plain public text.
- The gateway shows `public_text("IDN-074")` and `public_text("IDN-076")`. PLT-051 (partner lane) lists IDN-070 to IDN-073; adding IDN-074 and IDN-076 to it needs the partner's agreement.
- A staff account linked to a customer person with no record can no longer approve staff changes until the row is repaired (fail closed). If such a link is on the requester or on either party, every approver is refused for that request, a founder request naming that account is refused, and a settle of an applied change is refused; the flag stays, so the settle repeats after the repair.
- Plan: PLT-048. Tier 3. Needs both founders before it is Accepted.

## Supersedes
none (amends ADR-0085's apply paragraph: the apply, revert-to-pending and stale-approver sentences).
