# Session log: web-062-record-screens-line-break-guard

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / sonnet-5-6
Plan IDs: WEB-062

## Summary
The CSV export of #948 guards a formula sign after a line break again (the partner's Medium at 2389a6b81); the import takes the apostrophe off.

## Files touched
- web/app/src/records/csv.ts: `\r` and `\n` in `guard` and `csvValue`
- web/app/src/records/bulk.test.ts: line break cases and round trip; a tab or CR then plain text; a foreign cell through `csvValue`

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-062: the partner's short look at this push. A lone CR in a stored value (only possible from a service record) is dropped on import, and the apostrophe after it stays.
