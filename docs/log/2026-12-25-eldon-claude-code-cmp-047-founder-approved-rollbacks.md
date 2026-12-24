# Session log: cmp-047-founder-approved-rollbacks

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Builds the answers that both founders gave on 2026-12-24 to Q-947 and Q-948 (option a in both). Third PR of the row, on top of #1021.

## What was built
- Q-947: when the founder who approved a running roll-back is no longer a founder, another founder approves the rest (`approve_rollback_again` in `scheduler.py`).
- Q-948: a founder takes one company back to an older version without a schedule (`emergency.py`). The sign-in counts for exactly this company, market, both versions, reason and request, once.
- ADR-0093 sections 1 and 6, contract assumption 14 (text only) and the README describe both.

## Decisions inside the answers
- Q-947 covers a founder who left. An approval that still counts is not replaced, and a missing or changed one is not repaired.
- Q-948 says "without a schedule". So it is refused while a schedule still moves companies to the version this one leaves: that schedule would count the company as tested, or move it forward again. It is allowed beside a roll-back.

## Open
- `rollback_pin` in `packpublish/workflow.py` must use the new path. PR #1014 changes that file, so this follows after its merge.

## Tokens or cost
Unknown.

## Next step
CMP-047: register the event type after #1006, then what the README lists as still open.
