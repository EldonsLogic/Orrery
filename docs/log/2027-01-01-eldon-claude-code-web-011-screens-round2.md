# Session log: web-011-screens-round2

Date: 2027-01-01
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W82 for the coordinator of Eldon's side)
Plan IDs: WEB-011

## Summary
The findings of the second model's read of part 2 are fixed, with the small points left from part 1. The start page now opens part by part, by the right to read.

## Files touched
- `web/app/src/home/parts.ts` (new), `src/access/pages.ts` (`homeParts`), `components/shell/HomeView.tsx`, `components/home/HomeScreen.tsx`, `components/home/DemoHome.tsx`: each figure, the cash, what waits, the day and each kind of event has its record types. A part shows only to a role that may read all of them.
- `web/app/src/access/sample.ts`: the sample plan names purchase orders and purchase invoices, which the start page shows.
- `components/shell/SessionProvider.tsx` and the module views: the tabs ask the same question as the pages; without a session there is no answer to fall back on.
- `web/app/README.md`: what the screens test covers, and the three places where the table is stricter than the server.

## Decisions
- No new decision. The server gives the company's figures to the role ids `owner` and `accountant`. The start page keeps to these ids and asks for the right to read as well: the stricter of two readings.

## Findings
- The sample accountant has no right to read items, so the event about low stock is gone from that start page. The sample owner sees what was there before.

## Tests
See the pull request. Not checked: a real session, a screen reader by hand.

## Tokens or cost
Unknown.

## Next step
Second model's read of this round.

## Addition, the read of this round
The second model approved it with four small points, now fixed:
- The practice company's figures are requested only if all four of them are open to the person.
- If the open parts have nothing to show, the start page lists what the person can open.
- Two rules of the start page have a test now: the notice about what waits, and the word "entered so far".
- The README says that a role with another id gets no overview, and that changing a role's label changes nothing.
