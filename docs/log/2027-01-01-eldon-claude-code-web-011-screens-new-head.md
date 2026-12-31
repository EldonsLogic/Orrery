# Session log: web-011-screens-new-head

Date: 2027-01-01
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W82 for the coordinator of Eldon's side)
Plan IDs: WEB-011

## Summary
WEB-011 part 2 stands on the new head of part 1, which has the fixes for the partner's read of #1249.

## Files touched
- `web/app/src/access/pages.ts`, `web/app/README.md`: both sides joined. The export follows part 1's new rule; a new record and an import still need the list and the record as well, now named among the places where the table is stricter than the server.
- `web/app/src/components/shell/HomeView.tsx`: the figures are kept with the session they were read for, and only the open parts are drawn.
- `openTools` in `pages.ts` asks the export page for an export tool.
- Tests beside them.

## Decisions
- None.

## Tests
See the pull request.

## Tokens or cost
Unknown.

## Next step
A read of the new head by a different model, then the pull request for part 2 after #1249 is merged.
