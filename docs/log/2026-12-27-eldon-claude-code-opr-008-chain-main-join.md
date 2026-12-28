# Session log: opr-008-chain-main-join

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-008

## Summary
`main` at `ec22eaf88` is taken into the stack of #1096, #1101, #1102, #1071, #1014 and #1056 once, at the bottom (#1096), and carried up from there. Only documentation tables clashed.

## Solved by hand
- `contracts/README.md`: rows of both sides; each version number comes from the side that changed it. From #1102 on, the event stream row names the additions of both sides and stands at 0.10.0.
- `contracts/events.md` (from #1102 on): version 0.10.0; the 0.8.0 paragraph of `main` stands before the 0.10.0 paragraph of the PR.
- `docs/decisions/INDEX.md`: rows of both sides in ADR order.
- `docs/PLAN.md` and `docs/open-questions.md`: by `scripts/merge_bookkeeping.py`.

## Checks
- The `merge-bookkeeping` check stays red on this stack: `contracts/README.md` clashed and is outside the files it accepts, and older joins of the stack fail it too. The joins need a read (ADR-0102 item 7).

## Decisions
- None.

## Next step
The reviews of the six PRs, from the bottom up.
