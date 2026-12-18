# Session log: web-029-projects-design

Date: 2026-12-18
Author: eldon
Tool and model: claude-code / Claude Sonnet 5.5
Plan IDs: WEB-029

## Summary
WEB-029 design pass on Projects (`/projects`), one screen per PR: board, timeline and calendar. Presentation only; same strings, views and permissions.

## Files touched
- `web/app/src/components/projects/`: title block with hairline (also on denied), segmented view switcher, card status and due date on one line, calendar rules inside one panel with muted weekday and day figures and tinted blank days, timeline bar on a track.
- Fixed: at 375 the calendar's hidden day names widened the page by 227px.
- Two tests: title block, switcher pressed state.

## Checks
- `pnpm lint`, `pnpm typecheck`, `npx vitest run` (1439 passed), `node --test scripts/*.test.*` (253 passed), `pnpm build`, repo hygiene.
- Screenshots (kept outside the repo), static export in headless Chrome: three views, en and ar, light and dark, 375, 768, 1024, 1440, plus forced colors at 1440 in Arabic; no horizontal page overflow.
- Not checked: screen reader, Safari, Firefox, hover and keyboard focus on screen, touch, empty and denied states on screen, tenant theme.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-029 stays `doing`. Seen, not changed: on phones the timeline bars sit off screen in the table scroller.
