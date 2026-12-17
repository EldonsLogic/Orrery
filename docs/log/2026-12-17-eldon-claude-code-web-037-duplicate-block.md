# Session log: web-037-duplicate-block

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-037

## Summary
WEB-037 follow-up slice after #735 merged: a Duplicate control on every block row (keyboard and pointer), with a fresh id, focus on the copy and a live announcement. Fixtures only; nothing is sent or saved.

## Files touched
- web/app/src/components/email-builder/: fixture (duplicateBlock), Builder, tests
- web/app/src/ui/Icon.tsx: copy icon
- web/app/messages/{ar,en}.json: blocks.duplicate, blocks.duplicated

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Row stays doing. Seen, not fixed: `node --test scripts/` fails in this worktree (Node 22 directory arg); vitest run passes. Arabic strings need a native read.

## Review fixes (Opus review of #798)
- Reverted web/app/tsconfig.json to main (dev-server rewrite). Focus test now checks the copy's row; new UI test for Duplicate disabled at 40 blocks and enabled after a remove; Arabic blocks.duplicated uses «نُسخت الكتلة»; removed the no-op ternary in duplicateBlock. Arabic still needs a native read.
