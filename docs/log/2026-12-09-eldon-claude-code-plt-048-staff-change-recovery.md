# Session log: plt-048-staff-change-recovery

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: PLT-048

## Summary
Staff change apply recovery (PR #473 line-by-line follow-up), stacked on PLT-047 (#629). The apply of an approved staff change and its `applied` mark are now one transaction, a request left `applying` is reclaimed after a 60 s lease and re-applied, a lost reply after commit is recorded as `applied_late` and notified without a deny, `put_staff` is a compare-and-set against the row the caller read, and the staff factor flag is derived inside the write. Tier 3.

## Files touched
- services/control-plane/identity/models.py: `StaffChange.claimed_by`, `claimed_at` (the lease runs from `claimed_at`).
- services/control-plane/identity/repository.py: `apply_staff_change` (field-only writes on current rows plus the change row, one `_cas_apply` transaction; None when the claim was lost or the change is already applied) replaces `set_staff_founder` and `change_staff_link`; `transition_change(..., expect)` compares the claim too; `put_staff(staff, expected)` compares against the caller's row; `set_staff_mfa(staff_id, derive)` derives the flag on every try and refuses a precomputed value.
- services/control-plane/identity/service.py: `approve_staff_change` reclaims an `applying` request whose lease ran out (`STAFF_CHANGE_LEASE` = 60 s, audited `staff.change.reclaimed`), re-runs every approver check, re-reads after an error (`applied_late` if this approver's write committed), else records `apply_failed` and hands the request back to pending (left `applying` if the store is down, reclaimed later).
- services/control-plane/identity/mfa/service.py: staff factor flag passed as a derive function.
- services/control-plane/tests/identity/test_plt048.py: 17 new tests, written first. test_plt034.py, test_plt034_round3.py, test_mfa_service.py: hooks moved to `apply_staff_change`, `put_staff` callers pass the row they read, `applied_unmarked` test now checks `applied_late`.
- docs/PLAN.md: PLT-048 done.

## Decisions
- No ADR: recovery of the ADR-0085 apply flow, same approver rules; the in-memory store derives the factor flag in the compare-and-set loop, a real store must do it in the same transaction (repository docstring).

## Tokens or cost
Unknown.

## Next step
Line-by-line review of #629 and this PR (Tier 3). Follow-ups in the PR body.

## Review fixes (Eldon line-by-line on #636 at a4857465)
- Row set back to doing while fixing, then done once item 1 held. Merged #629's fixes (fad43ede) into this branch first.
- Item 1 (blocking): hand back first, `apply_failed` only after a successful hand-back; lost reply is `applied_late`; neither known is `apply_outcome_unknown` (not a deny, IDN-074) and the next approve call settles it once through `notice_pending`.
- Item 2: an interrupt after a committed write is recorded and notified, then re-raised. Item 3 (Medium): `put_staff_audited` and `put_staff_pair` take the caller's rows (`expected`). Item 4: random `claim_id` compared on every change-row write. Item 5: test for `applying` with no claim time. Items 6, 8: repository docstrings. Item 9: `applied` is terminal in `transition_change`.
- ADR-0110 (Proposed) amends ADR-0085's apply paragraph; INDEX row added. Existing tests' audited writes now pass the row they read.

## Delta review fixes (Eldon line-by-line on #636 at 4324ff66)
- Row set back to doing, then done once N1 held.
- N1 (blocking): settle is one durable order (record `applied_late`, notify, clear `notice_pending` last); a failed record or clear leaves the flag and answers IDN-074, never plain success.
- N2: a later approve call settles only after the requester, party and same-person checks, records `approved_by` and `settled_by`, answers IDN-073 and writes no approve allow; the normal path notifies and clears inside the apply lock.
- N3: covered by the N1 order. N4: a re-read showing another claim or a pending row is `apply_failed` plus IDN-073, not unknown. N5: an applied row allows only `notice_pending` true to false. N6: named in ADR-0110.
- Open point decided: the staff-change approver check uses `same_human_as_any`, the same rule as the PLT-047 gates; `_link_group` removed.
- ADR-0110 rewritten to match the code step by step. PLT-051 (partner lane) not edited; IDN-074 named in the PR body.
