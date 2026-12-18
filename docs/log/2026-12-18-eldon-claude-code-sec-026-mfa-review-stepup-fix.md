# Session log: sec-026-mfa-review-stepup-fix

Date: 2026-12-18
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-026

## Summary
One fix round on PR #832 for the security review (4 Low, 1 Info) and the partner's round-1 review (1 Medium, 7 Low): code, tests and ADR-0047 fixed; README and Q-483 recorded as outside this round's allowed paths.

## Files touched
- services/control-plane/identity/service.py: `set_tenant_mfa_for_all` refuses a non-human caller (IDN-070) before the role check and the ticket (security Info, partner L4); comment on why `step_up_redeemer` stays a plain attribute (partner L3).
- services/control-plane/reviewqueue/queue.py: `decision_digest` docstring names the exact note trim rule, Python `str.strip()` (partner L5).
- services/control-plane/tests/identity/test_sec026_stepup_mfa_for_all.py, tests/reviewqueue/test_rq_sec026_stepup.py: expiry at 119 s and 120 s, a ticket minted by another member or reviewer, a service caller refused without touching the redeemer (partner L2).
- docs/decisions/ADR-0047-mfa-design.md (Proposed): F2 as-built note for #832; "Not yet wired" now lists `claim`, `clear_hold`, feature flags and ADR-0118 (security L2, partner L1).

## Findings recorded, not fixed here
- README `services/control-plane/README.md` (security L1, partner M1) and the Q-483 note in `docs/open-questions.md` (security L2): outside the allowed paths of this round; replacement text in the PR body. Needs a founder's word to edit in this PR, or the next SEC-026 slice.
- `clear_hold` on the 300 s window (security L3, partner L6): next SEC-026 slice, a `review.clear_hold` ticket bound to item id and head seal.
- Race between `decide` and `hold_item` (security L4): pre-existing on the merge base, fails closed (RQ-011, nothing approved); compare-and-set on the head seal when the real store exists (Q-483).
- `step_up_redeemer` set-once (partner L3): `repo`, `roles` and `audit` are equally swappable in process, so a guard on one port adds nothing; comment added.
- Size over 400 lines (partner L7): noted; mostly tests.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
SEC-026: move `clear_hold` (and `claim`) to a single-use ticket; update the control-plane README and Q-483 once allowed.
