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

## After the partner's review (claude-sonnet-5-5, comment at 2f169b2e5)
- An invoice that is paid in part says "Partly paid" ("تم سداد جزء منها"), and a supplier invoice says "Partly paid" and "Paid" as well. Before, its word came from the steps of the plan, and the plan has no step "Paid" for supplier invoices. The accounting system under the product has the same two states for both kinds of invoice, by the open amount (its public source, version 15, read on 2026-12-25). It also has "Unpaid" and "Overdue": here an invoice with nothing paid keeps the plan's own word ("Submitted") or "Recorded", and late stays a count of days beside it, in Reports and on Home.
- On Records an unpaid supplier invoice is no longer drawn in green: only "Paid" is the end of an invoice. In the filter the two steps stand after the entry, in the order an invoice passes them.
- The sums: thirteen companies (five currencies, one of them with three decimals; without VAT, with it on top, inside the prices; late invoices; the largest company), each with nothing, only its invoices, all but one payment and everything approved. The practice page, Records, Home with Reports and Departments, the reminders of today and of a later day, and nine questions of Ask in both languages (one of them for every document) were written out before and after the change. 367,863 values compared: only the words of these invoices, the steps in their history and the lists of steps differ, no amount, count or date.
- The plan page has a test of its own (`PracticeBuilt.test.tsx`): not approved, approved, a failed check, a month that did not pass, a refusal, an answer that cannot be read, a build that is not the demo, in both languages, drawn through the whole page.
- The size of a stored company: the service refuses one above 400,000 characters. The largest needs 264,797 (one more than before; the service adds a few short keys of its own), so about 135,000 are left. The words of a payment come only with an approval, and an approval makes the answer smaller by more than they add (226,070 with everything approved). The test now says so and checks it; its own reserve of one half stays as it was.
- The sentence in the header of `practiceParts.test.tsx` names no commit any more.
- Broken on purpose, 17 rules (8 on the pages, 9 on the server): a named test went red for each.
- Checks on this machine: the test files `test_practice_progress`, `_records`, `_figures`, `_three_decimals`, `_beside`, `_ask_documents`, `_reminders`, and the two web files. The rest: GitHub's runs.
