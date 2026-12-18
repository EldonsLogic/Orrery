# Session log: web-029-inbox-list-design

Date: 2026-12-18
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-029

## Summary
WEB-029 design pass on the inbox list (`/inbox/`), one screen per PR. Presentation only: same strings, filtering, links and permissions.

## Changes
- Title block as on reports: h1 role, both notices under it, hairline; content capped at 72rem.
- Filters: search on its own line with channel and status side by side; one line, search widest, from 48rem of content.
- Conversations in one panel with hairline dividers; name strong, preview and time quieter; hover and inset focus ring from tokens.
- One test: both notices sit in the header with a single h1.

## Files touched
- `web/app/src/components/inbox/InboxViews.tsx`, `Inbox.module.css`, `inbox.test.tsx`

## Checks
- `pnpm lint`, `pnpm --dir app typecheck`, `npx vitest run` (1437 passed), `node --test scripts/*.test.*` (253 passed), `pnpm --dir app build`, `check_repo_hygiene.py`.
- Screenshots (kept outside the repo), static export in headless Chrome: en and ar, light and dark, 375, 768, 1024, 1440, before and after; no horizontal overflow. The thread screenshots are byte-identical before and after.
- Not checked: screen reader, Safari, Firefox, keyboard focus and hover on screen, forced colors, empty, no-match and denied states on screen, tenant theme.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-029 stays `doing`. Inbox thread (`/inbox/[id]`) is the next screen. Seen, not changed: inbox times are 12-hour (the home screen uses 24-hour; the formatter is shared with the thread); the Arabic select chevron sits against the edge (`web/app/src/ui`, outside this slice).
