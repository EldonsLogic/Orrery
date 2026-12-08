# Session log: bpl-071-review-wording

Date: 2026-12-04
Author: eldon
Tool and model: claude (Sonnet 5.5)
Plan IDs: BPL-071

## Summary
Applied Eldon's line-by-line review changes on PR #505 (wording only, no logic) and merged `plan-rows-leftovers` into the branch.

## Files touched
- services/discovery/owner_approval/labels.json: English "until they are checked and covered"; Arabic لم تُفحص (UNVERIFIED by a native speaker).
- services/discovery/quote/labels.json: same wording for quote.warning.blocks_production.
- services/discovery/quote/generate.py: comment now says an uncovered component may have a request but is never priced (Q-403).
- docs/PLAN.md: merge conflict only (kept base BPL-070 row and the PR's BPL-071 `done` row).

## Decisions
- None.

## Tokens or cost
Small.

## Next step
Native-speaker check of the Arabic wording (UNVERIFIED); Eldon merges PR #505 when ready.
