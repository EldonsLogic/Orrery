# Session log: bpl-025-join-main-1227

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: BPL-025

## Summary
`main` at c9abf4590 (after #1096, #1101, #1102, #1071, #1014 and #1114) taken into #1100, whose head was 7974ae4b. No word of the contract, of ADR-0171 or of an answer changed.

## Files touched
- `docs/decisions/INDEX.md`, `docs/open-questions.md`: the only two files that clashed. Merge commit d082449ce has the result of `scripts/merge_bookkeeping.py`, every row of both sides kept.
- `docs/open-questions.md`, in the commit after the merge: the rows of Q-1000, Q-1001 and Q-1011 moved into number order among the rows of `main`. Moved only, no word changed.

## Decisions
- None.

## Checked
- The added and removed lines of the PR against `main` are the same before and after the join, in all eight files.
- `check_merge_bookkeeping.py` passes the merge commit d082449ce. It stays red on the PR for two older joins, fcbe55181 and 935074b94, as it was before this one.
- A trial merge with #1056, which goes in before this PR, has no clash.

## Tokens or cost
Unknown.

## Next step
- After #1056 is on `main`, this PR should merge without another join.
