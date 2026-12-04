# Session log: gov-089-partner-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code, Claude Opus 5.5
Plan IDs: GOV-089

## Summary
Fixed the partner's CHANGES review of PR #498 (head `a32f68fb`). A single-operator release of an engaged tenant or money kill is now a sealed audit record that moves no version. Every kill-release proposal is sealed too. All kill releases use the reserved proposal bucket, with a per-proposer cap. `approve` reads the version before the epoch check. The plan row and the security note now carry the decisions.

## Files touched
- services/control-plane/featureflags/store.py: `record_event` (sealed, no version bump), `EVENT_ACTIONS` hidden from the tenant view, reserved release bucket for all kill releases with `MAX_RELEASE_PER_PROPOSER`.
- services/control-plane/featureflags/admin.py: sealed refusal when the target is engaged, sealed proposal record (withdrawn if it cannot be written), version read order in `approve`.
- services/control-plane/tests/featureflags/test_flags_kill.py: six new tests, written first, and the refusal test updated.
- docs/security/money-kill-release.md: rules 4, 7 and 8, and the rollback limit.
- docs/PLAN.md: GOV-089 row names one role for both levels and the permanent `money` pin.

## Decisions
- Recorded (made by Eldon at the line-by-line on 2026-12-04, items 5 and 17): one role (`restricted_role`) covers both levels, and a `money` pin is permanent. Both are now in the plan row and the security note. ADR-0076 is unchanged (still Proposed).
- Open for Eldon: the break-glass sentence (partner's round 2 item 6).

## Tokens or cost
Unknown.

## Next step
Eldon: the break-glass rule. Follow-up outside this row: a deploy runbook line saying a promotion into `money` ships in its own release. The launch drill waits on DSC-023.

## Eldon's decision (later the same day)
- Break-glass: adopted the partner's sentence as written (Eldon in chat, 2026-12-04). It is rule 9 of `docs/security/money-kill-release.md` and part of the GOV-089 row, enforced by role provisioning (honest limit added).
