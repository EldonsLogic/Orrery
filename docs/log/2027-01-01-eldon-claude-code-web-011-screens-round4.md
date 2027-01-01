# Session log: web-011-screens-round4

Date: 2027-01-01
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W104 for the coordinator of Eldon's side)
Plan IDs: WEB-011

## Summary
The last findings on part 2 of WEB-011 are answered: the two gaps without an owner are Q-1049, and a closed page that no role opens says so.

## Files touched
- `docs/open-questions.md`: Q-1049, where the web app gets the applied plan and the first owner from. `docs/PLAN.md`: the WEB-011 row names it.
- `web/app/src/components/shell/PageGate.tsx`, `web/app/src/access/pages.ts` (`closedToAll`), `web/app/messages/`: the text for a page that no role opens, in English and Arabic.
- `web/app/src/components/manufacturing/ManufacturingViews.tsx`: a work order links to its bill of materials only if that page opens.
- `web/app/src/access/pages.ts`: a view or a tool name is looked up safely; the comments say where the table is stricter or looser than the server and what two parts of the start page are counted from.
- `web/app/README.md`: the same lists, in full.
- Tests beside them: three forms of address, a reader of one record type per module, and the new text.

## Decisions
- None. Q-1049 has a recommended option and waits for an answer.

## Findings
- An owner on the purchasing or inventory department, on a page of a module that is off, or on an unknown address was told to ask the owner.
- The sources under a chat answer still link without asking the table. The page they lead to is closed by the guard; the README says so.
- One sentence in ADR-0159 calls the partner's answer a choice on recommendation "by their own words"; the words are the coordinator's. The ADR was outside this task's files.

## Tests
See the pull request. Not checked: a real session, a browser, a screen reader, the build of the online demo.

## Tokens or cost
Unknown.

## Next step
The other side reads the difference. OPR-011 waits for this row.
