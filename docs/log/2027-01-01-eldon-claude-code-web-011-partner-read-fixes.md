# Session log: web-011-partner-read-fixes

Date: 2027-01-01
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W82 for the coordinator of Eldon's side)
Plan IDs: WEB-011

## Summary
The points of the partner's read of #1249 at 9442257c are fixed: two Mediums and all Lows.

## Files touched
- `web/app/src/access/pages.ts`: an address is read as the page server reads it; the export follows the roles of its tool and the rule of the figures; a scope that names places beside `company` or `own_records` gives nothing; the comments name every place where the table is stricter than the server.
- `web/app/src/access/sample.ts`: the sample plan has the export tools that its rights lead to.
- `web/app/src/components/shell/`: Home keeps its figures with the session they were read for; `PageGate` starts every page anew for another company, person, role set or session.
- `web/app/src/components/blueprint/BlueprintView.tsx`: the first owner's sample plan says that it is a sample.
- Tests in `pages.test.tsx` and `access.test.tsx`; `web/app/README.md`.

## Decisions
- No new decision. Two readings of an address: closed. This includes a word of the table in other capitals.
- The export stays stricter than the server: a field hidden in any record type closes it.

## Findings
- The other views that keep data over a change of company were safe already (keyed or tagged), or are covered by the new start in `PageGate`: the chat, the record dialogs and lists, the draft orders on Home, everything typed.

## Tests
See the pull request. Each new rule was broken once and a test failed each time. Not checked: a real session, the hosting of the static files, a screen reader by hand.

## Tokens or cost
Unknown.

## Next step
A short check of these fixes by the partner's side; then WEB-011 part 2 (local).
