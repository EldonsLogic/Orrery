# Session log: cmp-047-second-review-1021

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
PR #1021 takes in the fixes of the second security review of #1008. The review found nothing open in #1021 itself (Claude Sonnet 5.6, at `842c631c`, RULES 42 PASS).

## What changed here
- #1008 has a new way to take a company off its draft (`remove_draft`). That is a pin change too, so the company now gets its own event for it, in the same write as the row: kind `removed`, no new version, no staff id and no reason.
- `PinStore.put_row` takes the event. The real store (CMP-054) must write both in one transaction.

## Tokens or cost
Unknown.

## Next step
CMP-047: Q-947 (another founder approves a running roll-back again) and Q-948 (a roll-back outside a schedule), as a third PR on top of this one.
