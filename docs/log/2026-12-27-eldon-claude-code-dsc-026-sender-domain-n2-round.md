# Session log: dsc-026-sender-domain-n2-round

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: DSC-026

## Summary
PR #1070 takes in PR #1051, and with it PR #1007 with the fix of the Medium N2 (a waiting event is settled for one address only). Q-976 has Eldon's answer to its open case. No code of this pull request changed.

## Files touched
- The merge: three clashes in `connectors/email/README.md` joined by hand (the words of this branch, with the new table of #1007, its new test file and Q-729 answered).
- `docs/open-questions.md` (Q-976) and `connectors/email/README.md`: Eldon's words "Yes, stop at once" to the case that another company proves the same domain. That is what the code does.

## Checks
- Email connector 2,592 passed, all contracts 1,405, messaging connector 234.

## Decisions
- None.

## Left
- ADR-0163 still calls that case open for Eldon in two places (Approved by, and the founders' points). This round did not cover that file.

## Tokens or cost
Unknown.

## Next step
The fix is read in PR #1007. DSC-026 stays `doing`.
