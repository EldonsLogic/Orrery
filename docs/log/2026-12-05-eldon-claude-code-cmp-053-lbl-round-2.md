# Session log: cmp-053-lbl-round-2

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: CMP-053

## Summary
Eldon's line-by-line round 2 on #503 (changes since 965faef6, 13 items) with an independent review of the Risky items, plus the open points of Eldon's re-check and the partner's round 3 at 48d351e3. Main merged in (base #489 merged), PR retargeted to main.

## Files touched
- services/control-plane/packupgrade/scheduler.py: public `approval_statement` and `action_statement`; `release` and `rollback` spend the founder's step-up on their own statement (`statementDigest`), hold stays verify-only; comment on when the create step-up is spent; ADR-0093 cited.
- services/control-plane/packupgrade/fakes.py: `FakeStepUps.add(..., statement=)` models bind-at-issue; `consume` refuses another statement and leaves it unspent.
- services/control-plane/packupgrade/ports.py, README.md: retry rule after a spent create step-up, release/roll-back spending, runbook line for a roster tenant that leaves before it is moved, the `current` to `moved` race, ADR-0093.
- services/control-plane/tests/packupgrade/test_packupgrade_lbl2.py: 8 tests (written first): lost answer seen as `current`, failed audit write and lost create race spend the step-up, release/roll-back single use, hold verify-only, issued statement mismatch.
- docs/PLAN.md: merge resolution only (main's GOV rows kept, the PR's CMP-053/054 rows kept).

## Decisions
- A roster tenant that leaves its cohort before it is moved keeps holding the market (fail-closed, Eldon's re-check); per-tenant exclusion stays README open item 6.
- Size exception: the PR is about 2,250 lines and scheduler.py about 580 lines (over the ~400-line PR and ~500-line file guides). Kept as one Tier 3 unit because the review is at round 4 and a split now restarts it; splitting scheduler.py is left to the CMP-054 real-ports work.

## Tokens or cost
Unknown.

## Next step
Partner re-review of the new head; ADR-0093 (PR #520) acceptance; CMP-054 real ports.
