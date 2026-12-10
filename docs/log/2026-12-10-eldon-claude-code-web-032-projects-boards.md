# Session log: web-032-projects-boards

Date: 2026-12-10
Author: eldon
Tool and model: Claude Code / Sonnet 5.5
Plan IDs: WEB-032

## Summary
Projects screens (board with project swimlanes, timeline, calendar) at `/projects/` on fixtures from the BPL-053 contract.

## Files touched
- docs/PLAN.md: WEB-032 `blocked` to `doing`.
- web/app/src/components/projects/: screen, three views, logic, synthetic fixture, CSS, tests.
- web/app/src/app/(app)/projects/page.tsx: route; views filtered by the session's roles, deny by default.
- web/app/messages/{en,ar}.json: new `projects` namespace.

## Decisions
- Unblocked: capability matrix section 9 is signed by both founders (2026-12-09) and ADR-0076 is Accepted; BPL-053 is done. The screens make no engine writes, so M1's exit is not needed.
- Read-only: moving a card is an engine write, so no drag and drop yet. Timesheets are not part of this row.
- Review is Tier 2: the PR also changes docs/PLAN.md, so QA-025 cannot report `tier1=ok`.

## Checks
- `web`: lint, typecheck and build passed; vitest 967 passed; `node --test scripts/*.test.mjs` 238 passed. `pnpm test` itself stopped locally with MODULE_NOT_FOUND from `node --test scripts/` on Node 22.23.5, so the two parts were run separately.
- Viewed in the browser from the built export: Arabic dark (board, timeline, calendar), Arabic light (calendar), English light (board, timeline, calendar), English dark at phone width (timeline).

## Tokens or cost
Unknown.

## Next step
Review the WEB-032 PR. Arabic copy needs a native-speaker check (RULES 32).

Added on the coordinator's instruction (allowed paths widened): sidebar link (shown only to roles that may see a projects view) and page title entry for `/projects/`, with a test; vitest 968 passed. Seen in the browser: the link shows and is current. The tab title reads "Seshna" on `/projects/` and also on `/chat/`: RouteTitle writes "Projects | Seshna" into a second `<title>` element behind the static one. That affects existing routes and is not fixed here.

Low review findings fixed: the loading spinner has a name; a task ending before it starts shows a plain message and no bar; the calendar week starts Saturday in Arabic and Monday in English (the date picker preview's convention; the tenant's own week setting is not read yet); each day is read as a full date. vitest 974 passed; English calendar seen in the browser, the Arabic one covered by tests only.
