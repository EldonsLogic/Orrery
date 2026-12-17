# Session log: opr-027-web-client

Date: 2026-12-17
Author: eldon
Tool and model: claude-code
Plan IDs: OPR-027

## Summary
The notification list on the updates stream shows an unread count and a mark-all-as-read button (en and ar plurals), tested through the fake feed. The transport, parser, cursor replay and error handling were already merged (#660, #738, #766). Model: Sonnet 5.5.

## Files touched
- web/app/src/updates/UpdatesView.tsx, UpdatesView.module.css: unread count and mark-all-read
- web/app/messages/en.json, ar.json: notifications.unread, notifications.markRead
- web/app/src/updates/unread.test.tsx: four tests

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
OPR-027 stays doing: the shell-wide badge (client lifted above home), per-surface reload on revisions, and the server items listed on the row. Web tests: 1385 pass.
