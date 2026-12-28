# Session log: web-010-main-join

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-010

## Summary
`main` is taken into #1056, at first at `3dd0c0810` and last at `c9abf4590`, which holds the five PRs below it (#1096, #1101, #1102, #1071, #1014). Only `docs/decisions/INDEX.md` clashed, once: the row of ADR-0159 (this PR) and the row of ADR-0157 (#1047) stood in the same place.

## The joins
- `035139507`, `main` at `3dd0c0810`: `docs/decisions/INDEX.md` is the result of `scripts/merge_bookkeeping.py`, both rows kept. `fcd17e589` then puts ADR-0157 before ADR-0159, so that the two stand in number order.
- `09dd016c7`, `main` at `d2e4f45f5`, and `b8ecec42e`, `main` at `c9abf4590`: nothing solved by hand. They were needed because the PRs below were merged one by one: after each of them this branch and `main` had two common ancestors, and GitHub called the PR conflicting where git saw no clash. Now there is one, `c9abf4590`.

## Checks
- Against `main` at `c9abf4590` the PR shows its own 31 files and this log. The 31 are line for line the change it had over #1014 at `afc5b8f3f`.
- Rows: PLAN 610, open questions 706, decision index 159, contracts table 27; none lost, none doubled.
- After the first join: `services/studio/tests` 5067 passed; web 133 files, 3672 tests passed; English and Arabic messages hold the same 2953 keys. The later joins added three rows of open questions and #1114 (gateway spool).
- At `b8ecec42e`: `contracts/tests` and `services/control-plane/tests/members` 1499 passed, web types clean.
- `check_docs.py`, `check_repo_hygiene.py`, `check_plan_independence.py`: OK.
- `merge-bookkeeping` passes `035139507`. It fails the two later joins because of the two common ancestors, and older joins of the stack where files outside its list clashed.

## Not run
- The gateway and engine tests: `main` changed those folders and this PR does not.

## Decisions
- None.

## Next step
The read of the join and the reviews of WEB-010.
