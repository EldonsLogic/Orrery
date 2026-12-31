# Session log: web-011-review-fixes

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W82 for the coordinator of Eldon's side)
Plan IDs: WEB-011

## Summary
The findings of the second model's read of part 1 (head 8262f188) are fixed: the first owner reads the plan, and the table of pages follows the server's rules for figures, exports and the approval.

## Files touched
- `web/app/src/access/`: `pages.ts` has one line per address (a page below a line is closed without its own) and the server's rules for figures, exports and the approval; `plan.ts` reads hidden fields, record types with their rows, and the figures of a report; `sample.ts` gives the sample plan the two record types that the figures count.
- `web/app/src/components/blueprint/`, `src/blueprint/access.ts`: the plan page asks the table and draws the draft for the first owner. This piece of part 2 came forward.
- `web/app/src/components/approval/SampleApproval.tsx`, `src/approval/fixture/index.ts`: the sample review stands under the name of the company that is open.
- `web/app/src/components/shell/`: `useOpens` in `SessionProvider`; the focus stays in the page after "Try again".
- Department, report and record list pages: the samples offer only what the table opens.
- `web/app/README.md`.

## Decisions
- No new decision. Field rules are read from the plan, not treated as unknown: the contract has them (`hiddenFields`, `visibleToRoles`). A record type that a role names and the plan does not describe counts as one that hides.
- One rule is stricter than the server: beside a role for a part of the company, a person gets no figures at all.

## Findings
- What changed for the sample people: purchasing and stock are closed for everybody (no figures on the server); a seller has no export; an accountant exports orders and invoices, not customers; owner and seller in one person get no figures, because a field is hidden from the seller.
- The sample Blueprint has no credit notes and no payments, which the server's figures count. Without them nobody would see a figure, so the sample plan adds them.

## Tests
See the pull request. Not checked: a real session, a screen reader by hand.

## Tokens or cost
Unknown.

## Next step
WEB-011 part 2 (local): the module and settings screens ask the table.
