# Session log: opr-027-web-stream

Date: 2026-12-17
Author: eldon
Tool and model: claude-code
Plan IDs: OPR-027

## Summary
The web updates list reads the real SSE stream (`POST /v1/agent/updates`, same-origin, cookie) when `NEXT_PUBLIC_LIVE_UPDATES=1`; fixture port stays the default. Synthetic data only.

## Files touched
- web/app/src/updates/LiveUpdates.tsx: flag `liveUpdatesEnabled`, picks `createSsePort` with the page language (allowed path list: web/app/src/updates/** only)
- web/app/src/updates/LiveUpdates.test.tsx: three tests (default calls nothing; flag on opens the stream with cookie, language and surfaces only; no session opens nothing)
- docs/PLAN.md: OPR-027 row note

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
OPR-027 stays doing: gateway SSE-unbuffered check, async stream and thread budget, disconnect slot test, tenant_mismatch counter, contracts listing. Flag stays off in deployed builds until the async stream lands. View: set NEXT_PUBLIC_LIVE_UPDATES=1 in web/app, point the dev proxy at a services run; default build shows the fixture list on /home.
