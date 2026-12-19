# Session log: qa-014-app-screens

Date: 2026-12-19
Author: eldon
Tool and model: claude-code / Sonnet 5.5
Plan IDs: QA-014

## Summary
The axe run now also mounts the shell, records, chat, blueprint and reports screens in ar (RTL) and en, with data loaded or the state opened: 0 violations. No screen needed a change.

## Files touched
- web/app/src/ui/axe.test.tsx: client-rendered screen list and run
- docs/specs/qa-014-accessibility-audit.md: covered screens and limits

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
QA-014: console screens (slice 3); contrast in a real browser and the screen-reader pass stay with a person.

## Found, not changed
- The chat approval card links to `/approvals/`; the app has no such route (`/approval` and `/inbox` exist). `chat.test.tsx` pins `/approvals`.
- Server-rendering the auth forms logs next-intl `INVALID_KEY` (message keys containing "."); message files are outside this slice.
