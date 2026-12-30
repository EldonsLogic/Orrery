# Session log: cmp-047-review-1090

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Fixes the four Low findings of the security review of PR #1090 (Claude Sonnet 5.6, RULES 42 PASS at `329c136a`), and gives a person a sentence where an emergency roll-back meets an unreadable record.

## What changed
- L1: `PinSource` gives the loader only a pin with every field that the pin contract asks for. A test damages each field and compares with the schema.
- L2: `PP-041` says that the same request can be sent again and never acts twice.
- L3: the reference check in the contract tests accepts an empty floor for a draft or no pin, and nowhere else. The contract needs it: a draft also loads in a market that has no signed index yet. On the strict side: a floor row that is there but damaged now gives a draft nothing either.
- L4: the event has `kid`, read from the publish record. Without a valid one no pin moves.
- `packupgrade/labels.json`: two sentences in English and Arabic for the screen, with what to do next.

## Decisions
- ADR-0166 (Proposed) and events.md 0.7.0 are changed in place, because neither is merged.

## Open
- The Arabic sentences are not read by a native speaker yet. No screen shows them yet.
- The row still waits for the partner's answer to Q-971 and Q-972.

## Tokens or cost
Unknown.

## Next step
CMP-047: the review of these fixes, then the partner's line-by-line read.
