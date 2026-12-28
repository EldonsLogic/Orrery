# Session log: cmp-047-main-into-1021

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
PR #1021 takes in main at `f91454ac2`, with #1008 (Q-980) in it. The base of the PR is main now.

## Solved by hand
- `packupgrade/scheduler.py`, `_roll_back_step`: main's condition `_blocked_reason(r)` holds this branch's condition (permanent, and a code of `ROLLBACK_BLOCKING_CODES`) as its first half and adds the company's own settings (Q-980). It is asked only after this branch's rule: the registry has settled the forward move (`cancel_upgrade`). The codes of the refusals stay in the hold's audit entry.
- `tests/packupgrade/test_live_checks.py`: main's cases, with this branch's company ids.
- ADR-0093 section 6 and `packupgrade/README.md`: this branch's text plus main's sentences on Q-980.

## Adapted without a conflict
- `tests/packupgrade/test_rollback_settings.py` (new in main): the company ids have the form of ADR-0099. Two cases with an answer that is neither a move nor a refusal expect `rollback_unknown`, the state this branch gives such an answer, where main had `rollback_failed`. Both hold the schedule and end no company.

## Added
- One test with three cases for both rules together: the settings do not fit and the forward answer was lost. No answer of the registry holds, a move that never happened ends `cancelled`, and a company that somebody else put on the target holds.

## Tests
Pack upgrade and registry 680 passed; pack publisher and pack contracts 151 passed. Three deliberate breakages of the joined code were each caught (the condition without the settings, the settings asked before the registry's own record, no answer taken as landed).

## Tokens or cost
Unknown.

## Next step
CMP-047: the same join in #1050 and #1090, then the partner's review.
