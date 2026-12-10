# Session log: sec-026-n2-n5-f2-f4

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-026

## Summary
SEC-026 slice 2. This is the code that needs no outside infrastructure: ADR-0047 N2, N5, F2 and F4, plus ADR-0118 (Proposed) on who may revoke sessions, remove members and suspend a tenant (Q-149). The KMS adapter and the real store are out of scope. Stacked on PLT-048 (#636). The row stays `doing`.

## Checked missing before building (base origin/plt-048-staff-change-recovery)
- N2: the staff rows already had compare-and-set (PLT-048). On the customer side, `IdentityService._bump` still wrote the whole membership row from an earlier read, and `MfaService._after_change` wrote the whole person row.
- N5: no mark and no repair. A failure after the factor write left sessions alive.
- F2: only the 300 s window existed (`require_step_up`), plus interim spends in the review queue and feature flags. There was no grant and no `step_up_available`.
- F4: no notice on a factor change or a lockout. The store could not tell "just locked" from "still locked".
- ADR for Q-149: none in docs/decisions.

## Files touched
- services/control-plane/identity/repository.py: `bump_membership_session` and `set_person_mfa`, built on `_cas_membership` and `_cas_person`; in-memory versions too.
- services/control-plane/identity/service.py: `_bump` goes through the field-only compare-and-set; new `step_up_available`.
- services/control-plane/identity/errors.py: IDN-065 (step-up grant) and IDN-075 (row changed by another request), each with plain public text.
- services/control-plane/identity/mfa/service.py: the change mark, the session end before the write, repair before issue and in `_caller`, `step_up_for` and `redeem_step_up`, the required `notices` and the lock notice.
- services/control-plane/identity/mfa/stepup.py (new): the grant record and binding checks.
- services/control-plane/identity/mfa/store.py: `Attempts.new_lock`, change marks, the step-up grant store with atomic take, and expiry of grants.
- services/control-plane/tests/identity/test_sec026_hardening.py (new): 21 tests. 20 fail on the base. The one that passes is the "no notice for a stranger" case, which holds trivially there.
- tests/identity/mfa_helpers.py, test_mfa_throttling.py, test_mfa_throttling_review.py: pass the new `notices` argument.
- tests/identity/test_mfa_review_fixes.py: the two concurrent-remove tests now replay the rival's write at the store. Its session call now finds every session already ended, which is N5 working as intended.
- docs/decisions/ADR-0047-mfa-design.md (Proposed): "as built" notes for N2, N5, F2 and F4.
- docs/decisions/ADR-0118 (new, Proposed) and INDEX.md.
- services/control-plane/README.md: the code range and the open-item line.

## Task trail
- Baseline: `pytest services/control-plane/tests -q` gave 1021 passed. After the change: 1042 passed.
- Base check: copied the new tests onto the base identity package. 20 of 21 failed, for the intended reasons: a deactivation was undone, an old token still verified, the methods were missing.

## Decisions
- N5 without a shared transaction: mark, then end sessions before the write, then repair first and deny on failure. ADR-0047 records this.
- A last-factor removal refused by the pre-check ends no session. A removal refused by the store after a concurrent removal does end sessions (the fail-closed side).
- Notices: the outbox is required and only enqueues. A failure is audited and never blocks.

## Tokens or cost
Unknown.

## Next step
Follow-ups for the SEC-026 owner, listed in the PR body: wire F2 into the review queue, feature flags, support grants and DSC-009; enforce ADR-0118 in code; write the staff-role ADR (Q-225 (b)); add compare-and-set on tenant rows; build the KMS `SecretBox` and the real store (Q-222).
