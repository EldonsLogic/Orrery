# Session log: shell-unread-badge

Date: 2026-12-18
Author: eldon
Tool and model: claude (Sonnet 5.5; Opus advisor)
Plan IDs: OPR-027

## Summary
Every shell screen shows the unread badge from one stream per tab, and the inbox and projects screens are mounted again when their surface revision changes. The row stays doing.

## Files touched
- web/app/src/updates/LiveUpdates.tsx: shared provider (stream, resume, read state), shell badge link, surface reload.
- web/app/src/updates/UpdatesView.tsx, UpdatesView.module.css: read state passed in; badge styles.
- web/app/src/components/shell/AppShell.tsx: provider, badge, reload wrapper.
- web/app/src/updates/shell.test.tsx: new tests.

## Decisions
- Reload is a remount of the screen, skipped while the user has typed on the page or has focus in it. A skipped update is not replayed; the screen reads afresh on the next revision or navigation.
- Only /inbox (inbox) and /projects (board) are mapped. There is no HR screen. The screens still read fixtures, so a remount shows the same data until they read a port.
- On phones the badge shows the number only; the accessible name carries the full existing string.
- A revision that goes down (new client) is not news; the default fixture port replays no live.update, so flag off mounts nothing again.
- No new strings.

## Checks
- vitest 89 files, 1447 tests pass; node --test scripts/*.test.mjs 253 pass; typecheck, lint and app build pass.
- Screenshots viewed: inbox Arabic dark, inbox Arabic light at 375px, home English light, inbox English and Arabic light at 800px.

## Tokens or cost
Unknown.

## Next step
OPR-027: the remaining service-side items on the row; wire screens to their ports so a reload reads new data.
