# Session log: web-029-table-lows

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-029

## Summary
The four Low findings of the APPROVED review of #1048 (Tier 2, shared table).

## Files touched
- web/app/src/ui/Table.module.css: the phone floor of a wrapping first column weighs one class, so CRM's fitted tables take it off again.
- web/app/src/ui/Table.tsx: a held record-list row passes Cmd, Ctrl and Shift clicks on to its link and opens it in a new tab on a middle click; a focused scroll box keeps its tab stop until blur; a row click leaves more controls alone.
- web/app/src/ui/Table.mounted.test.tsx, ui.test.tsx, tableEdges.test.tsx: tests, seen red first.

Then the three Lows of the review of #1086: a middle press (which may start scrolling, as on Windows) and a Shift press (which would select text) are held back on a row of a held table, and `input`, `select`, `textarea` and `label` have tests.

## Decisions
- A middle click uses window.open: in headless Chrome a middle click made by a script opened no tab, while Cmd and Shift did.

## Tokens or cost
Unknown.

## Next step
Review of this PR.
