# Session log: recheck-d-515

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-014

## Summary
Eldon's re-check of #515: the isAdmin Blueprint contract row is renumbered from BPL-070 (collided with #497) to BPL-081 in PLAN, ADR-0091 and Q-791; ADR-0091 item 2 now says `auth_time` moves only on a password-plus-factor sign-in (Q-791 (3)); Q-793 records the #472 point 4 decision (strict memory.* sink built in OPR-023 after PLT-036).

## Files touched
- docs/PLAN.md, docs/decisions/ADR-0091-adminclaims-trust-boundary.md, docs/open-questions.md

## Decisions
- Q-793 (Eldon, recommended option).

## Tokens or cost
Not measured.

## Next step
Security review of ADR-0091 before Accepted.
