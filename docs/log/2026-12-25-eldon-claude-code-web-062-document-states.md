# Session log: web-062-document-states

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
Cut one part out of `web-062-online-service` at 79ec0413c into its own pull request: how far each document of the practice company is, in the same words on every page; a build list that opens to its names; what customers owe once everything is approved. It stands on `web-062-practice-ask-main` (#1036), because the answers of "Ask" take their words from the same place.

## Files touched
- Server: `services/studio/practice/progress.py` (new), `month.py`, `figures.py`, `records.py`, `splits.py`, `build.py`, `ask.py`.
- Pages: `components/practice/{BuildSection,MonthSection,OwedSum,port}`, `Practice.module.css`, `components/blueprint/{BlueprintView,LiveBlueprint,PracticeBuilt}`, `components/home/HomeScreen.tsx`, `components/departments/DepartmentPage.tsx`, `home/{port,practice,practiceParts,types}.ts` (all under `web/app/src`), both message files.
- Tests: `test_practice_progress.py` (new), `test_practice.py`, `_figures`, `_records`, `_splits`, `_stock`; `practice.test.tsx`, `home/practice.test.tsx`, `practiceParts.test.tsx`, `approval.test.tsx`; two fixtures, written by `pages_fixture_text()` in `test_practice_stock.py`.

## Decisions
- None.

## Checks on this machine
- 869 tests of Ask and 477 web tests of the touched folders pass; types and ESLint clean. The other test files of the practice company, whole suites and builds: GitHub's runs on the pull request.
- On the demo branch 18 rules of this part were broken once each, and a named test went red for each.

## Left
- In the pull request of the online service: the memory of plans that passed the validator, and the digest that is worked out once.
- With the online service, when #981 is on `main`: a button on the search page that searches as another role.

## Tokens or cost
Unknown.

## Next step
WEB-062: the menu entries and titles of the pages in #981 and #1038, then the online service.

## One rule more
- A step that the visitor made by approving another document names that document (`approved`: an invoice or a payment), so the page can say "You approved the invoice". The words are in #1068. With the name on every such step the new test is red.

## After the first review (claude-sonnet-5-6)
- The line on the plan page before the approval says what will be done and promises no result: "we build it and test it once you approve this plan", in both languages.
