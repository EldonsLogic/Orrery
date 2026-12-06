# Session log: gov-082-lbl-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-082

## Summary
Applied Eldon's line-by-line review of #443 (7 items): only ADR-0038 moves to Accepted; ADR-0039, ADR-0040 and ADR-0042 stay Proposed because their own preconditions are not met. Merged origin/main first.

## Files touched
- docs/decisions/ADR-0038-secrets-management.md: acceptance line confirms the post-#453 text; "Approved by" names Eldon, the partner and the SEC-028 security review (item 2).
- docs/decisions/ADR-0039, ADR-0040, ADR-0042: reverted to main (no change in this PR).
- docs/decisions/INDEX.md: only the ADR-0038 row says Accepted.
- docs/PLAN.md: GOV-082 row names ADR-0038 only.

## Decisions
- Item 3 (ADR-0039): keep Proposed. Its item 11 requires the detail doc's Q-292 and supersession wording to be reworded before acceptance (role-and-permission-mapping.md lines 14 and 175 still say Q-292 blocks implementation); that file is outside this PR.
- Item 4 (ADR-0040): keep Proposed. Its item 26 says it is not Accepted before ADR-0038, ADR-0039 and ADR-0041; ADR-0039 and ADR-0041 are Proposed, and item 22 (D-3) is still open.
- Item 5 (ADR-0042): keep Proposed. Its own precondition (Open Questions 1, 4, 5 and the section 6 "open" items closed, both founders' line-by-line review) is not met.
- Item 6: merge only after the partner's acceptance comment is on the PR.

## Tokens or cost
Unknown.

## Next step
- Partner: acceptance comment for ADR-0038 on #443, then merge; GOV-082 to done.
- New rows needed for ADR-0039 (Q-292 rewording in role-and-permission-mapping.md, then accept), ADR-0040 (after 0039 and 0041, D-3 closed) and ADR-0042 (Open Questions 1, 4, 5, section 6 open items, line-by-line).
