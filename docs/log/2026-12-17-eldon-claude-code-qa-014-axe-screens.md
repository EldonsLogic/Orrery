# Session log: qa-014-axe-screens

Date: 2026-12-17
Author: eldon
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: QA-014

## Summary
Added the automated axe-core check the audit recommended: auth forms, component preview and the four department homes, in en (LTR) and ar (RTL), 0 violations; a control test proves it can fail. QA-014 stays `doing`: real-browser and screen-reader checks remain.

## Files touched
- web/app/src/ui/axe.test.tsx: the axe run
- web/package.json, web/pnpm-lock.yaml: axe-core 4.14.1 as a root dev dependency
- docs/legal/licence-register.md: axe-core row (MPL-2.0, dev only, unmodified, not shipped)
- docs/specs/qa-014-accessibility-audit.md: what the run covers and does not

## Decisions
- axe-core is MPL-2.0 (weak copyleft). Dev and test only, never bundled, so the file-level copyleft is not triggered. Founders to acknowledge in PR review.

## Tokens or cost
Unknown.

## Next step
QA-014: add shell, records, chat, blueprint, console and reports screens to the axe list; real-browser colour contrast and screen-reader pass (docs/runbooks/screen-reader-test-protocol.md).
