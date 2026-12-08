# Session log: web-029-fix-w2

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: WEB-029

## Summary
Fixed Sam's round-5 findings on #366: language switch (stable phone button, borders inside 44px, drawer offset), pending trigger style, Q-772 condition in WEB-028 row.

## Files touched
- web/app/src/components/shell/LanguageSwitch.tsx, Shell.module.css: phone swaps the two-button group for one stable button plus a hidden current label; coarse-pointer borders fit 44px; drawer uses the shared bar offset; aria-disabled trigger styled inactive
- web/app/src/styles/foundation.test.ts, shell.test.tsx: tests for each
- docs/PLAN.md: WEB-028 row carries the Q-772 Google Fonts exception

## Decisions
- None new; open items are listed in the PR comment.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Browser check of Tab and Enter in both directions and RTL is still owed (WEB-029).
