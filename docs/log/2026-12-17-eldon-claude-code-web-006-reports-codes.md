# Session log: web-006-reports-codes

Date: 2026-12-17
Author: eldon
Tool and model: claude-code
Plan IDs: WEB-006

## Summary
The reports adapter keeps `bad_request` and `rate_limited` and reads `Retry-After` (whole seconds, capped at 300); the reports screen shows plain Arabic and English messages for both and holds the retry button until the wait ends. The live end-to-end run is blocked: no server route serves /v1/reports yet (OPR-046, ADR-0126). Checked in a local dev server with a patched fetch.

## Files touched
- web/app/src/lib/liveData.ts: route codes, Retry-After parse, useCooldown
- web/app/src/components/reports/ReportsView.tsx: retry button waits out the limit
- web/app/src/reports/{types.ts,messages/en.json,messages/ar.json}: retryAfter, two messages each
- web/app/src/lib/liveData.test.tsx, reports/reports.test.tsx: tests
- docs/PLAN.md: WEB-006 row drops the finished codes item (WEB-025 keeps it for departments)

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
WEB-006 stays `doing`: OPR-046 routes, session cookie (Q-270 item 5), live refresh. WEB-025: same codes for the departments screen.
