# Session log: web-062-practice-pages

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
The judge demo's practice company page (`/practice/`): build steps and checks, the made-up month compared figure by figure, and what waits for a person. Base: `web-062-whole-product-shell` ed81b677.

## Files touched
- `web/app/src/app/(app)/practice/page.tsx`: the page; not found without the online switch.
- `web/app/src/components/practice/`: port, screen, three sections, reveal, styles, fixture, tests.
- `web/app/messages/{en,ar}.json`: block `practice`.
- `web/app/demo-pages.json`: `practice` is ready.
- `components/shell/SideNav.tsx`, `components/RouteTitle.tsx` and its test: menu link and title.
- `components/shell/demoShell.test.tsx`, `lib/demoPages.test.ts`: they listed `practice` as not built.

- Later in the session (review): the held invoices, bills and payments are one compact table with the shared reason said once; the fixtures are real output of `services/studio/practice` at `qa-009-practice-company` 4a4bc8d10 (`fixture.json`, `fixture-released.json`).

## Decisions
- None.

## Checks
- Web unit tests 1837 of 1839: `demo/demo.test.tsx` "lists only the three working screens" (en, ar) fails as it already did on the base branch; that folder is another writer's.
- Script tests, typecheck, lint, online build and normal build pass.
- Browser, with a local stand-in that answers from the fixture: en and ar, 375 and 1280, light and dark, four states.

## Tokens or cost
Unknown.

## Next step
The server route `GET /v1/demo/practice` and `practice` in `PAGES` (wiring package, WEB-062). Arabic needs a native reader.
