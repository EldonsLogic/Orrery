# Session log: web-062-demo-records

Date: 2026-12-19
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-062

## Summary
Demo build only: a created or edited customer and sales order is kept in the tab and shows on its screens; home and reports show the same month sales.

## Files touched
- web/app/src/records/demoStore.ts, submitAction.ts, demo.test.tsx: the store, its write path and tests
- web/app/src/components/records/{DemoScreens,RecordForm}.tsx, components/home/{DemoHome,HomeScreen}.tsx: screens
- web/app/src/app/(app)/{home,reports,records}: wiring; web/app/messages, web/app/README.md

## Decisions
- A demo order stores the subtotal only; VAT and total stay empty because tax maths belongs to the tax service.

## Tokens or cost
Unknown.

## Next step
WEB-062: browser walk-through of the flag-on build. Transitions, imports and department pages do not use the demo store.

## Review fixes
- Stored demo data is shape-checked on read; non-numeric money edits are refused; `NEXT_PUBLIC_DEMO_STORE` joins the deploy guard; the demo home sales figure shows without a trend.
