# Session log: cmp-047-round-2-1008

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Answers to the partner side's review of PR #1008 at `94f4b03c` (3 Medium, 3 Low, RULES 42 PASS).

## Findings
- M1: the registry checks the approved window of the company's own cohort before a forward move, at the first check and again just before the write (`approval.py` `forward_refusal`; `window_not_open`, `window_ended`). PLAN row CMP-054 says that only the scheduler can write the schedule store.
- M2: not decided here. Q-980 has three options for both founders; until then the market waits, as before.
- M3: PLAN row CMP-054, `ports.py` `commit_pin` and the README name what a last check cannot cover: a withdrawal, a raised floor or a hold in the moment of the write.
- L1: only a founder pins a draft (`firstpins.py` `repo_pin`). A service may still create a company's first row; ADR-0152 says so.
- L2: ADR-0152 says that a first signed version after a draft is `initial` with the draft as `fromVersion`.
- L3: the row of CMP-044 is the partner's; the two reads are asked for in the answer to the review.

## Decisions
- `window_not_open` can pass later, `window_ended` never can. A company whose call arrives after its window ends `failed` and the schedule holds `move_failed`, as for any other refusal.

## Tokens or cost
Unknown.

## Next step
CMP-047: the same round for #1021, #1050 and #1090, then one push per branch.
