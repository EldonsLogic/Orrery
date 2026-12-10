# Session log: opr-027-web-updates-client

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: OPR-027

## Summary
Web client for `notification.new` and `live.update` on a fake feed: wire parser, stream state and a notification list, with params rendered as text only.

## Files touched
- web/app/src/updates/: new. `wire.ts` (parser), `client.ts` (state and `UpdatesPort`), `fake.ts` (synthetic feed), `UpdatesView.tsx` and its CSS module, `updates.test.tsx` (written first).
- web/app/messages/en.json, ar.json: new `notifications` namespace. The Arabic is unreviewed (ADR-0033).

## Decisions
- No new ADR; follows ADR-0097. The wire's `message` and `titleKey` are ignored: titles come from the web catalog with no placeholders, and each param is a separate isolated text child, so a withheld param leaves no hole.
- The cursor is kept in memory and sent back unchanged; a refused cursor is retried once without one; a 401 or 403, or a mid-stream `permission_denied` error, clears the list.

## Checks
- In `web/`: lint, typecheck, vitest (913 passed), `node --test scripts/*.test.mjs` (238 passed), build and bundle check all pass. `pnpm test` as written fails locally on Node 22 at `node --test scripts/` (directory argument), before any test of ours.
- Not checked: no browser or screenshot review, since the view is not mounted on any route.

## Tokens or cost
Unknown.

## Next step
OPR-027 stays `doing`: SSE transport behind `UpdatesPort` (including reconnect timing), mounting `UpdatesView` in the app shell with a design pass in a browser, the real feed, resolver and role map, the gateway SSE check, load measurement, and listing the path and events in `contracts/`.
