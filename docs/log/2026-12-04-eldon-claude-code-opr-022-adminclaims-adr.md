# Session log: opr-022-adminclaims-adr

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-014

Task row OPR-022 (PR #472) is not on main yet (it is added by #371), so the task trail names OPR-014, the per-tenant memory row the admin calls extend.

## Summary
Drafted ADR-0091 (Proposed): the trust boundary for `AdminClaims` used by the memory admin calls in PR #472 (Sam's round-2 point 5), as Eldon decided on 2026-12-04 (own small PR, ADR Proposed).

## Files touched
- docs/decisions/ADR-0091-adminclaims-trust-boundary.md: new ADR (who mints, two-layer verification, one tenant per claim, no caller-supplied roles, humans only, fail closed, audit of every use and refusal, break-glass relation, required tests).
- docs/decisions/INDEX.md: row for ADR-0091.
- docs/open-questions.md: Q-751 (minting enforcement), Q-752 (operator override authority), Q-753 (step-up strength for reveal).

## Decisions
- None taken. ADR-0091 is Proposed; three founder decisions are open as Q-751 to Q-753, each with a recommended option.
- ADR number: 0091 is free on origin/main (highest 0083) and on all 75 open PR branches (0084 to 0090 in use there; no branch, PR title or body mentions ADR-0091 or higher). Q numbers: open branches reach Q-742; Q-751 to Q-753 leave room for sessions running in parallel.
- No advisor call: the session runs on Opus and the founder's rules allow Fable only when named; cross-model review of the PR is still required.

## Tokens or cost
Unknown.

## Next step
Eldon's line-by-line review and the partner's review of ADR-0091; answer Q-751 to Q-753; then OPR-023 builds the route with the ADR's tests as acceptance criteria (OPR-022, OPR-023).
