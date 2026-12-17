# Session log: web-006-live-report

Date: 2026-12-17
Author: eldon
Tool and model: claude-code
Plan IDs: WEB-006

## Summary
Report screen gets a Refresh figures button that runs the open report again (contract report-routes.md section 6: no stream surface, read on demand). Works in sample and live mode; AR and EN.

## Files touched
- web/app/src/components/reports/ReportsView.tsx: Refresh button.
- web/app/src/reports/messages/{en,ar}.json: controls.refresh.
- web/app/src/reports/refresh.test.tsx: failing-first test in both locales.

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
WEB-006 stays doing: live push refresh needs a reports surface on the stream (OPR-027 later minor); live switch-on needs the gateway cookie and pre-auth limits (ADR-0126 item 15).
