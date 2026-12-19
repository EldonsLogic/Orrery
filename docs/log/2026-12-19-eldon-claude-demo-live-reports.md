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

## Merge with main
- Merged origin/main (#850 and later). Conflicts in services/studio/README.md, web/app/README.md and the app reports page: both sides kept. Fixed two lint errors in lib/liveDataPages.test.tsx (unused mock parameters).
- Checks: studio pytest 184 passed, 3 skipped; web vitest 1605 passed; typecheck, lint, check_docs, scan_secrets, check_repo_hygiene pass.
- Not checked: browser view, Arabic RTL, light and dark themes.

## Review fixes (PR #863)
- The printed demo command sets `NEXT_PUBLIC_SERVICES_URL` without `NEXT_PUBLIC_LIVE_DATA`. That address alone selects the demo-host reports page, which keeps the draft-orders line; department screens stay on sample data.
- That page has its own note (`records.demo.liveReportsNote`) naming the synthetic Saudi dataset; `reportsNote` stays for the fixture-only demo store. Arabic unreviewed (ADR-0033).
- `demo_reports.py` puts the `metrics` module table and path order back after importing the operate services.
