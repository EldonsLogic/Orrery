# Session log: web-043-sam-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: WEB-043

## Summary
Fixed the five points of the partner's review of #483 (zakat Hijri/Gregorian choice with a 365/354 scaled rate, invalid deductions no longer read as zero, Saudi e-invoicing dates above SAR 375,000 no longer print the Wave 24 date, "not for misconduct" on the Saudi end-of-service case, "Opening equity" reworded to "Equity"). Tests added; 75 of 75 marketing tests pass.

## Files touched
- web/marketing/src/site/tools/{rules,zakat,readiness,copy}.ts: year basis, earlier_waves state
- web/marketing/src/components/site/tools/ToolWidgets.tsx: year choice, deductions error guard
- web/marketing/content/tools/tools.json: en and ar copy for the above
- web/marketing/src/__tests__/tools-calc.test.ts, tools-content.test.ts: new and updated tests

## Decisions
- None new. The Gregorian factor 365/354 is the reviewer's suggestion; the exact ZATCA figure stays UNVERIFIED and is labelled so on the page.
- The new Arabic wording is unreviewed by a native speaker.
- Accountant sign-off is NOT obtained; Eldon's line-by-line review is still owed. Neither is claimed anywhere.

## Tokens or cost
Small.

## Next step
Accountant sign-off (check the 2.57% figure and year-end versus opening equity); Eldon line-by-line review of WEB-043.
