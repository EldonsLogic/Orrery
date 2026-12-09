# Session log: web-006-reports-screens

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-006

## Summary
WEB-006 first slice: reports and dashboard screen at /reports/ over the OPR-008 report builder's view model, port-based with fixtures (like WEB-027). Stacked on PR #482; merges after it. Row stays `doing`: live adapter and nav link are follow-ups.

## Files touched
- web/app/src/app/(app)/reports/page.tsx: route, fake port, sample-data notice, no nav link
- web/app/src/components/reports/: ReportsView (list, period, table or key-figure tiles, error states), CSS module
- web/app/src/reports/: types (builder result shape), fixture and fake port, display formatting, own EN and AR catalogue (merged under `reports`, avoids editing the shared message files), tests
- docs/PLAN.md: WEB-006 todo to doing

## Decisions
- Figures are displayed as given (money is a decimal string, only formatted by Intl); the UI computes nothing. Line, bar and pie show as key figures because v0 metrics have one value (no dimensions).
- Builder refusal codes map to plain sentences by code; the code is never shown.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Live adapter behind the port once OPR-009 save path exists, nav link, charts once the semantic layer has dimensions (WEB-006 follow-up, WEB-025).

## Review fixes 2026-12-05
Rejected port.list/port.run now show an error with Retry (runReport, listReports; errors.network and list.error in EN and AR), an empty periods list no longer throws, and the minimum browser for exact figures is noted in reports/format.ts.
