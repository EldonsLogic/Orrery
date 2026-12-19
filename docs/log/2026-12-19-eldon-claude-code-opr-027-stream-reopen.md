# Session log: opr-027-stream-reopen

Date: 2026-12-19
Author: eldon
Tool and model: claude-code (Sonnet 5.5; Opus advisor)
Plan IDs: OPR-027

## Summary
Web client fixes for the open findings of the PR #738 review (M1 to M4, L2, L4). The row stays doing.

## Files touched
- web/app/src/updates/client.ts: `failures` count; one fresh connect after a mid-stream `permission_denied`.
- web/app/src/updates/LiveUpdates.tsx: failed streams reopen with the same backoff; `personId` in the reset key; no paused notice while a reopen is pending.
- web/app/src/updates/LiveUpdates.test.tsx, updates.test.tsx: tests.

## Decisions
- The warning shows after 3 failures in a row (`WARN_AFTER`); anything received with a cursor, or a finished stream, resets the count.
- The retry after `permission_denied` is allowed again only after a stream runs to its end. A 401 or 403 at open stays final.
- No new strings.

## Checks
- vitest 91 files, 1611 tests pass; script tests 268 pass; typecheck and lint pass. No browser run; app build not run.
- Seven new tests failed before the fix; the person, role set and session version tests each fail with that field removed from the reset key.

## Not done
- `NEXT_PUBLIC_LIVE_UPDATES` is absent from the deploy guard `LIVE_VARS` in web/app/next.config.mjs (a shared file, outside this change).

## Tokens or cost
Unknown.

## Next step
OPR-027: the service-side items on the row; add the flag to the deploy guard; wire screens to their ports.

## Before the flag goes on
- A retry after `permission_denied` connects with no cursor, so items already read come back as unread. Refreshing the token before it expires belongs to the live wiring.
- A permanent failure (404 while the route is off, 400, 429) is retried every 60 s per tab, and `Retry-After` is ignored.
