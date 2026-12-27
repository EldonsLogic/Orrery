# Session log: opr-008-chain-main-join-2

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-008

## Summary
`main` at `d16c5e961` (with #1050, #1111, #1036, #1006 and #1017) is taken into the stack of #1096, #1101, #1102, #1071, #1014 and #1056 once, at the bottom (#1096), and carried up from there. Only documentation tables and one changelog line clashed.

## Solved by hand
- `contracts/README.md` (#1096, #1101, #1102): rows of both sides; each version number comes from the side that changed it. The event stream row names the 0.6.0 addition of `main` (ADR-0149) in every PR; from #1102 on it stands at 0.10.0.
- `contracts/events.md` (#1102): version 0.10.0; the changelog line holds the 0.6.0 sentence of `main` before the 0.10.0 sentence of the PR.
- `docs/decisions/INDEX.md`: by `scripts/merge_bookkeeping.py` in #1102 and #1014; in #1014 ADR-0149 was then put before ADR-0150.
- `docs/open-questions.md` (#1014): by `scripts/merge_bookkeeping.py`.

## Checks
- The `merge-bookkeeping` check stays red on this stack: `contracts/README.md` clashed and is outside the files it accepts, and older joins of the stack fail it too. The joins need a read (ADR-0102 item 7).

## Decisions
- None.

## Next step
The reviews of the six PRs, from the bottom up.
