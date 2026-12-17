# Session log: web-006-live-report

Date: 2026-12-17
Author: eldon
Tool and model: claude-code, Sonnet 5.5 (claude-sonnet-5-5); review by Opus 5.5
Plan IDs: WEB-006

## Summary
Report screen gets a Refresh figures button that runs the open report again (contract report-routes.md section 6: no stream surface, read on demand). Works in sample and live mode; AR and EN.

## Files touched
- web/app/src/components/reports/ReportsView.tsx: Refresh button.
- web/app/src/reports/messages/{en,ar}.json: controls.refresh.
- web/app/src/reports/refresh.test.tsx: failing-first tests (refresh, focus, double click, stale answer, announcement).
- web/app/src/ui/Button.module.css: aria-disabled styled like disabled.

## Decisions
- None. Review fixes after Opus review: Refresh uses aria-disabled with an early return (focus stays on the button), a polite status line after a refresh, tests for the in-flight guard, stale answers and focus, each proven failing by a temporary mutation.

## Tokens or cost
Unknown.

## Next step
WEB-006 stays doing: live push refresh needs a reports surface on the stream (OPR-027 later minor); live switch-on needs the gateway cookie and pre-auth limits (ADR-0126 item 15).
