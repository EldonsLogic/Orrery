# Session log: opr-021-882-fix4

Date: 2026-12-20
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-021

## Summary
PR #882 fix 4: the two Low findings of delta security review 3 (line-by-line items 3 B and 5 B), both stricter only. `cancelation`, `cancelations`, `revocations` and `terminations` now end a document; `approvals` now decides an approval; a sibling that decides only by its word (such as `accepts_quote`) now makes its `from` state deciding.

## Files touched
- services/operate/toolapi/transition_call.py: `_DECIDING` gains `approvals`; `_ENDING` gains `cancelation`, `cancelations`, `revocations`, `terminations`; `decides_from` also counts `deciding_words(str(x.get("id")))`.
- services/operate/tests/toolapi/test_tool_calls.py: tests written first (9 failed before the change): new cases in `test_move_refusals`, `test_moves_that_end_a_document_refused` and `test_neutral_move_out_of_an_approval_state_refused`; the sweep's regexes take `approvals?` and `revocations?` and its sibling rule counts a deciding id. `services/operate/tests`: 3886 passed, 14 skipped.

## Decisions
- Eldon's line-by-line answers on #882 items 3 and 5: B. No contract change and no ADR: every change refuses more.

## Tokens or cost
Unknown.

## Next step
Founder re-review of #882 (Tier 3).
