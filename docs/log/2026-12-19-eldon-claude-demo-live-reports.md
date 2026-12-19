# Session log: demo-live-reports

Date: 2026-12-19
Author: eldon
Tool and model: claude (Sonnet)
Plan IDs: WEB-006

## Summary
/reports/ in the local demo now reads the real report routes on the loopback demo host, with synthetic figures.

## Files touched
- services/studio/demo_reports.py (new), apphost.py, README.md, tests/test_apphost_reports.py
- web/app/src/reports/demoPort.ts (new), app reports page, lib/liveDataPages.test.tsx, web/app/README.md

## Decisions
- None. The host applies its own token, owner and origin checks and then calls the OPR-046 core as the synthetic owner.
- Two demo report definitions: every Blueprint template report has a metric the service does not compute, so the owner would see none.

## Tokens or cost
Unknown.

## Next step
WEB-006/WEB-025: department pages show an error in the demo when NEXT_PUBLIC_LIVE_DATA=1 (host does not serve /v1/departments). OPR: metrics for the template reports (revenue by customer/branch, ageing, stock, VAT).
