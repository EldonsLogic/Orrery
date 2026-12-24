# Session log: web-062-practice-figures

Date: 2026-12-24
Author: eldon
Tool and model: claude-code, Claude Sonnet 5.6 (`claude-sonnet-5-6`)
Plan IDs: WEB-062

## Summary
Home, Reports and Departments can show the judge's own practice company (demo package E). `figures(plan, month, released)`
computes them in code; the web reads `GET /v1/demo/figures`, which the wiring work still has to serve.

## Files touched
- services/studio/practice/figures.py, services/studio/tests/test_practice_figures.py: new
- web/app/src/home/{practice.ts, PracticeState.tsx, PracticeLabels.tsx, Practice.module.css, practice.test.tsx, practice.fixture.json}: new
- web/app/src/home/{port.ts, types.ts}, reports/demoPort.ts, departments/demoPort.ts (new), app/(app)/reports/page.tsx,
  components/departments/DepartmentPage.tsx
- web/app/src/components/home/{HomeScreen.tsx, home.test.tsx}, web/app/messages/{en,ar}.json (`practiceHome`, `home.approvals`):
  paths added by the coordinator during the task

## Decisions
- Change of the product, in every mode: money on Home shows the exact amount with its currency's decimals; the approval
  list knows invoices, bills and payments, shows an unknown kind as a waiting item, and says nothing waits only at zero.
- Sales are shown before VAT, as the month's own row is; what customers and suppliers owe includes VAT.
- Home shows waiting sales beside entered ones; an order is never called entered; Refresh reads the figures again.
- The pages switch to the practice company only when `demo-pages.json` lists them in the group `practice`.

## Tokens or cost
Unknown.

## Next step
Wiring (WEB-062): serve `GET /v1/demo/figures`, move home, reports and departments to the group `practice`. Arabic needs a
native reader.
