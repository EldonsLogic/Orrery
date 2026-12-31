# Session log: web-011-screens

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W82 for the coordinator of Eldon's side)
Plan IDs: WEB-011

## Summary
Part 2: the module and settings screens, the plan page, the overview and the links between records drop their own role lists and ask the one table of pages.

## Files touched
- `web/app/src/access/`: `pages.ts` takes over the narrower rules of the screens and gives `viewsOf` and `openTools`; `plan.ts` reads the id of a module's view; `sample.ts` gives payroll its three lists; `screens.test.tsx` is new.
- `web/app/src/components/`: crm, inbox, manufacturing, marketing, email-builder, payroll, projects, records, home, settings (branding, users, documents), and `useTabOpens` in `shell/SessionProvider.tsx`.
- Removed: `src/settings/{branding,documents,users}/access.ts`, `components/shell/RecordScreens.tsx` (used by one test only).
- `web/app/README.md`.

## Decisions
- No new decision. Where a screen was narrower than the plan's module list, the narrower rule went into the table: sales pipeline, marketing, inbox, payslips and payroll exports.
- What a screen shows inside keeps its own rights: hidden fields, who may approve a payroll run, how much of the plan a person reads, the examples in the chat.

## Findings
- An accountant could open the payroll exports page and was told there that salaries are closed. The page is closed now, with the usual answer.
- With two roles of different scope on customers, "new" and "import" stayed open while the list was closed. They follow the list now.

## Tests
See the pull request. Not checked: a real session, a screen reader by hand.

## Tokens or cost
Unknown.

## Next step
Second model's read of part 2; the row closes on the coordinator's word.
