# Session log: bpl-id-renumber-469

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: BPL-047,BPL-076,BPL-077

## Summary
Plan IDs BPL-070 and BPL-071 were used twice (PRs 497 and 505 for other rows). Eldon decided to keep 497/505's IDs, so this PR's rows move: BPL-070 (engine mapping hash, touchesLedgerOrTax) is now BPL-076, BPL-071 (Blueprint schemaVersion chain) is now BPL-077. BPL-072 (grant_verifier) collides with nothing and is unchanged. BPL-073 to BPL-075 belong to PR 511. Older logs on this branch (2026-12-03 bpl-047-q87-operator-grant, bpl-047-review-changes, bpl-047-round-3) still name BPL-070 and BPL-071 in their old meaning; logs are append-only so they are left, read them with this mapping.

## Files touched
- docs/PLAN.md: rows BPL-070 and BPL-071 and the two mentions in the BPL-047 row renamed to BPL-076 and BPL-077 (3 lines)
- this log

## Decisions
- Renumber chosen by Eldon 2026-12-04. No ADR names the old IDs.

## Tokens or cost
Small.

## Next step
Later PRs on this branch cite BPL-076 and BPL-077.
