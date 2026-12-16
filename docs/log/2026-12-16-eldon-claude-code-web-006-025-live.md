# Session log: web-006-025-live

Date: 2026-12-16
Author: eldon
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: WEB-006,WEB-025

## Summary
Reports and department homes can read over HTTP behind `NEXT_PUBLIC_LIVE_DATA=1` (default off, sample data). No route serves those paths yet, and the notification stream has no surface for these figures, so no live refresh was added (Q-895).

## Files touched
- web/app/src/lib/liveData.ts, liveData.test.tsx: flag, guarded request, checks, periods, tests
- web/app/src/reports/httpPort.ts, departments/httpPort.ts: adapters with strict body checks
- web/app/src/app/(app)/reports/page.tsx, components/departments/DepartmentPage.tsx: port selection, rebuilt per tenant, role set and session
- web/app/src/{reports,departments}: `denied` sentence in Arabic and English
- docs/PLAN.md (remaining work on WEB-006 and WEB-025), docs/open-questions.md (Q-895)

## Delegated tasks
- None. Advisor consulted on the plan.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-006 and WEB-025 stay `doing`: server routes and contract (Q-895), session cookie (Q-270 item 5), a stream surface for reload.
