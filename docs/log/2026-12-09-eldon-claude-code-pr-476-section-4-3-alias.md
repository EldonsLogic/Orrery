# Session log: pr-476-section-4-3-alias

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-047

## Summary
Fixes the one contradiction an independent read found on #476: section 4.3 of the engine adapter contract said `engineTarget.adapter` must equal `adapterId` with no exception, while ADP-C-021 excepts the engine adapter's legacy alias.

## Files touched
- contracts/engine-adapter.md: section 4.3 bullet now carries the same parenthetical exception as ADP-C-021 (section 16, item 12). Contract version stays 0.2.1 (text only, no wire change).

## Decisions
- None new; follows the unversioned note already in the contract (ADR-0086 Proposed).

## Tokens or cost
Unknown.

## Next step
Sam re-checks section 4.3 on #476 (BPL-047).
