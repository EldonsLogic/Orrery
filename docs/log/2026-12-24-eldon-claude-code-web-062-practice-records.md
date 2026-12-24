# Session log: web-062-practice-records

Date: 2026-12-24
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Package D of the whole-product demo: the record screens of the online judge demo show the judge's own plan, filled from the sample month of their practice company.

## Files touched
- services/studio/practice/records.py, services/studio/tests/test_practice_records.py: approved plan and sample month in, record types, fields, rights and rows out
- web/app/src/records/{planData.ts,href.ts}: the answer of the service, the visitor's own changes in the browser tab, the addresses
- web/app/src/components/records/DemoScreens.tsx, app/(app)/records/page.tsx: one built page for every type and record, read from its address
- web/app/src/components/records/{RecordForm,RecordList,ImportWizard,ExportDialog,Cells}.tsx, records/{listModel,detailModel,importModel,submitAction,types}.ts: small options for those screens, and fixes that hold for every build
- web/app/demo-pages.json, components/shell/demoShell.test.tsx: the records belong to the practice company
- web/app/messages/{en,ar}.json: records.plan

## Checks
- See the hand-over of the package; the route itself is not in this branch.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
- WEB-062: online.py serves `GET /v1/demo/records` from `company_records`; the menu gets one entry for `/records/`.
