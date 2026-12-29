# Session log: dsc-026-contract-limits-1007-round

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: DSC-026

## Summary
PR #1051 takes in PR #1007 at `8dee4d7e0` (two Mediums fixed there, main at `7fbad8c0f`). Words only by hand; no code or schema changed here.

## Files touched
- Merge, by hand: `connectors/email/README.md` (this branch's text on contract 0.2.0 stands, with the new state of Q-729 and of the step to unblock an address), `docs/decisions/INDEX.md` (ADR-0158 beside ADR-0161 and ADR-0162), `docs/open-questions.md` (this branch's Q-973, Q-999 and Q-1004; Q-1003 and Q-1008 of main; Q-1005 of #1007). Every row of the three tables was compared by its ID with both sides: none lost, none doubled.
- `contracts/connector-email.md`: which delivery ends a waiting event, as built in #1007; Q-729 as answered; the 90 days stand until Eldon answers.
- ADR-0158 (Proposed): the same rule in decision 10, which parts no answer of Eldon's names, and that the 20 percent is the partner's word while Eldon's table says 80 percent for campaigns.
- `docs/open-questions.md`: Q-999 says that Eldon was shown the change as one of four points; Q-1004 says that the condition "the old check fails" is not in Eldon's row.

## Decisions
- None. The founders' answers are answers to questions: ADR-0158 stays Proposed.

## Left
- Campaigns that stop at 80 percent for both together (Q-999) and the step to unblock an address (Q-1005, point 2) are not built.

## Tokens or cost
Unknown.

## Next step
A reader of a different model reads the words of this round. DSC-026 stays `doing`.
