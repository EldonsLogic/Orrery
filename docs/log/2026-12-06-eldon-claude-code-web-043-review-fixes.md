# Session log: web-043-review-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: WEB-043

## Summary
Applied the independent review of #483 (items 1-4, 6, 7, 10, 11, 12, 14, 15, 17, 18, 23, 25, 30). Zakat now has a separate long-term financing field counted only up to the deductions, equity is stated as the start-of-year figure, the Gregorian rate reads 2.58% (2.5777%, Article 15(2)) with leap years not modelled, the base-floor claim is softened (Article 27(2)), Saudi Wave 24 and Wave 25 wording is corrected, Qatar is tagged recheck with the draft law marked UNVERIFIED, UAE nationals and Saudi probation are listed as not covered, money parsing no longer drops commas silently or throws above the bound, currency labels and the required mark come from the copy, "Ready" needs every step, and the Arabic nits are fixed. Tests written first and watched fail; all marketing tests pass.

## Files touched
- web/marketing/src/site/tools/{money,zakat,rules,readiness,copy}.ts: comma and bound parsing, financing cap, sources, band, copy types
- web/marketing/src/components/site/tools/{ToolWidgets,fields,ToolPage}.tsx: zakat fields, currency from copy, required mark, incomplete decimal, daily-rate source
- web/marketing/content/tools/tools.json: en and ar copy for the above
- web/marketing/src/__tests__/tools-calc.test.ts, tools-content.test.ts: new tests

## Decisions
- None new. Gregorian stays a choice (Hijri default unchanged); ZATCA multiplies by the rounded 2.5777% while the tool uses the exact fraction, stated in the not-covered list.
- Qatar draft law (May 2026) rests on secondary sources: marked UNVERIFIED in the copy.
- Accountant sign-off and native Arabic review are NOT obtained (WEB-044 gate before indexing).

## Tokens or cost
Small.

## Next step
Accountant sign-off; native Arabic review; follow-up row for the research note Q3 (Qatar), outside this PR's paths.
