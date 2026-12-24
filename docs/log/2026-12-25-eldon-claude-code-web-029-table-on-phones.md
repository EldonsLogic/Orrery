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

## Decisions
- None. Script is used because CSS alone cannot apply the half-width rule or take the tab stop away.

## Tokens or cost
Unknown.

## Next step
Draft PR, review by a different model. WEB-029 stays doing.
