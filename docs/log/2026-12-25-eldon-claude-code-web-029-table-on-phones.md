# Session log: web-029-table-on-phones

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-029

## Summary
The shared table says when more is to a side, and keeps the first column in view once scrolled (point N1 of the review of #1031).

## Files touched
- web/app/src/ui/Table.tsx, Table.module.css: frame with an edge sign per side; held first column; region and tab stop only when it scrolls
- web/app/src/ui/tableEdges.ts (new) and its tests: measures what is hidden on each side
- web/app/src/ui/ui.test.tsx, components/records/recordsDesign.test.tsx, components/crm/crm.test.tsx: updated to the new markup

## Checked in a headless browser (built app, one page at a time)
- Payroll runs, payroll run, Qatar file, record list, consent, work orders at 375, 768 and 1280, both languages, light and dark: measured; a selection viewed as pictures.
- Found and fixed there: the table widened its parent on the CRM pipeline; a 192 px first column could never be held on a phone; the arrow covered titles; the fade cut through a title.

## First review (Claude Opus 5.6): 2 Medium, 6 Low, all taken in
- Held column border is always there (the column flickered at some widths); a row of the record list opens by click while held.
- Tests now run the measuring; Tab keeps the place; focused links fully in sight; corners and scroll bars clear; arrow without a border.

## Decisions
- None. Script is used because CSS alone cannot apply the half-width rule or take the tab stop away.

## Tokens or cost
Unknown.

## Next step
Draft PR #1048, review by a different model. WEB-029 stays doing.
