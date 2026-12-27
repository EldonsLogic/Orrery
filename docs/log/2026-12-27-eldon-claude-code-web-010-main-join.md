# Session log: web-010-main-join

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-010

## Summary
`main` at `3dd0c0810` (with #1069, #1047, #1112 and #1122) is taken into #1056, the top of the stack of #1096, #1101, #1102, #1071 and #1014. Only `docs/decisions/INDEX.md` clashed: the row of ADR-0159 (this PR) and the row of ADR-0157 (#1047) stood in the same place.

## Files touched
- `docs/decisions/INDEX.md`: the merge commit `035139507` holds the result of `scripts/merge_bookkeeping.py`, both rows kept. The commit of this log puts ADR-0157 before ADR-0159, so that the two stand in number order.

## Checks
- The change of the PR against `main` is line for line the same before and after the join, in all 174 files.
- Rows: PLAN 610, open questions 706, decision index 159; none lost, none doubled.
- `services/studio/tests`: 5067 passed. Web: 133 files, 3672 tests passed; types clean. English and Arabic messages hold the same 2953 keys.
- `check_docs.py`, `check_repo_hygiene.py`, `check_plan_independence.py`: OK.
- While this ran, `main` moved to `d2e4f45f5` (#1096, the bottom of this stack, and #1123, three rows of open questions). git merged that without a clash, but the join and `main` then had two common ancestors, and GitHub reads only one of them and called the PR conflicting. So `main` at `d2e4f45f5` is taken in as well, by a merge with nothing solved by hand. The same will happen each time a lower PR of the stack is merged before this one.
- `merge-bookkeeping` passes the first merge commit of this join. It stays red on the PR for older joins of the stack, where files outside its list clashed, and for the merge of `d2e4f45f5`, because of its two common ancestors.

## Not run
- The gateway and engine tests: `main` changed those folders and this PR does not.

## Decisions
- None.

## Next step
The read of the join and the reviews of WEB-010.
