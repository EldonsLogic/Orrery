# Session log: web-062-demo-menu-ask-reminders

Date: 2026-12-24
Author: eldon
Tool and model: Claude Code, Claude Opus 5.6 (`claude-opus-5-6`); one writer on the branch, briefed by the coordinator
Plan IDs: WEB-062

## Summary
The online demo now has every page in one menu, questions and payment reminders for the practice company, users and roles, and the owner's own words in the chat.

## Files touched
- `web/app/demo-pages.json`, `SideNav.tsx`, `demoPages.ts`, `RouteTitle.tsx`: the menu and the page titles come from the one page list, in four groups, on every page.
- `services/studio/online_answers.py` (new), `online.py`, `demo_ai.py`, `pace.py`: `GET /v1/demo/reminders` and `POST /v1/demo/ask`, with the sign-in, origin, host, size, digest and limits of the other practice addresses.
- `services/studio/practice/`: reminders and answers take the digest of the approval; the month's line on invoice ages and the overdue answer say the same as Home and Reports.
- `web/app/src/app/(app)/ask/`, `(app)/reminders/` (new) and the links to them from Home, Reports, Approvals and the overdue answer.
- `styles/foundation.css`: one focus ring for every line or title that receives the focus from code.
- `PayrollViews.tsx`, `ConfirmWrite.tsx`: the question gets the focus, so a held Enter opens it and does not confirm it.
- `web/app/messages/{en,ar}.json`: the new lines, and "customers" on the staff console.
- Merges: the owner's-words branch (PR 899), the practice reminders and questions branch, and `main`.
- ADR-0141 (still Proposed) items 7 and 8, `services/studio/README.md`.

## Decisions
- Payment reminders have a page of their own in the menu, linked from Approvals, Home, Reports and the overdue answer.
- A typed question whose day limit or money limit is reached still gets an answer by buttons: the three nearest questions.
- ADR-0141 stays Proposed. The new texts of its items 7 and 8 need the partner's yes with the rest.

## Second round, same day: load runs, security reads 3 and 4, the walk
- `online.py`: the practice company is made in the background right after the approval. Sign out and Start again work at once, also while the AI is answering or a company is being made; what comes back later is neither kept nor, after Sign out, sent.
- `online_answers.py`, `pace.py`: questions and reminders read the stored company in a line of their own, with a share per company and per address. The numbers come from a load run with 19 judges at one address.
- `practice/ask.py`, `practice/reminders.py`: a few milliseconds from the stored company instead of a fifth of a second; no shared store of words; names of suppliers and items are taken out of the words for the AI too.
- `DemoArea.tsx`: the Back button and other tabs show nothing of a visit that ended.
- `MonthSection.tsx`, `PracticeScreen.tsx`, `PackDetail.tsx`, `Builder.tsx`, `OnboardingFlow.tsx`: each says what is true in the demo.
- `AppShell.tsx`, `MenuBelow.tsx`, `SideNav.tsx`: the menu scrolls in a box of its own and says when pages are below; the open page is always in view.
- Decision: Start again does not wait for a running question either; its result is thrown away.
- `reports/page.tsx`, `practiceHome.everyReport`: the Reports page says which reports it shows, the ones the practice month has figures for.
- `ApprovalsScreen.tsx`, `reports/page.tsx`: the links to the reminders have our link colour, found in the dark walk.
- `ExportViews.tsx`, `InboxViews.tsx`: the salary files and the inbox say which countries and channels they are for.
- `Crm.module.css`: the two large amounts of the sample sales page have room beside the menu on a tablet, found in the tablet walk.
- Merges: `main` with the accessibility checks (PR 929), the storage branch (PR 943) and the sign-in and chat branch (PR 946), whose words win in the two message files. ADR-0141 item 8 now gives the pace of the questions and says that Sign out and Start again work at once.
- One draft pull request runs the checks for the whole demo on GitHub. It is never merged.
- `scripts/check_licences.py`: reads an exact pin with the sha256 hashes of its files (`requirements-online.txt` has them), and knows a Python package under each spelling of its name when it looks for the exception. Name, version and licence are checked as before.
- Merge: the record screens branch (PR 948). Its line about made-up data stays in the frame alone, where every page has it (`DemoScreens.tsx`).
- `DemoSignIn.tsx`: a new sign-in in the same tab starts without the records that somebody typed before.
- `online.py`: the session cookie is set again at each visit, so it lasts as long as the stored words.
- `online.py`: the end day (`DEMO_END_DAY`), asked for by the partner on ADR-0141. The service does not start without it. From that day on every request but "Sign out" is answered with `ended`, and the sign-in page says it (`DemoSignIn.tsx`). After it, a start asks the AI provider nothing.
- Merge: the practice pages branch (PR 951, 6932f57a9) with its review fixes. The line that says whose records these are is one part now (`CompanyLine.tsx`): in the demo's frame it shows once.
- Merge: the storage branch (PR 943, d2fa6e37e). One process holds the database: the tests that act a restart close the old one first; two new tests with the container's own command (a second container stops by itself; a server that dies comes back and the judge is still signed in). Host steps: the old container stops before the new one starts, and what a judge sees meanwhile.
- GitHub's run of 712900f4d (PR 950): 1 of 1,972 Studio tests failed, `test_the_proxy_check_fails_without_a_proxy`: Linux took a reply of 2 MB into its send buffer for a visitor who does not read. The test server has one fixed send buffer now. All other steps green.
- Merge: the storage branch again (9bd439590). The lock on the database belongs to the process and is dropped when the same process opens and closes the file: a test walks through every route and then tries to take the file from a second process. Host steps and ADR-0141: a disk of its own, only the store opens the file.
- Stock, bank and cash box, all six reports, and who owes how long: the branch `web-062-practice-splits` (it contains `web-062-practice-stock`) is merged.
  The tests of the demo know the sixteenth waiting item and that quotes and credit notes have days of their own; Home and Departments have words for the new figures.
- "Ask your practice company" answers five questions more: stock on hand, money in the bank and the cash box, sales by customer, sales by branch, and when
  customers have to pay. Every figure is the one of Home, Reports and Departments, compared in the tests for each sample plan; opening balances and quantities are
  called made up. The two sentences that denied a bank account and a stock count are gone. What a button says is understood when it is typed.
- The chat pull request (#946) at its new head is merged: the notice stands above the passcode, a hung service is given up after 20 seconds, and an old step never
  answers a new question. On top of it stay the page of the end day and that a new sign-in forgets what the last person typed in this tab.
- #955 at 50d775b11 is merged (kind of business, invoice without VAT, the stream check of #944). By hand: eight files. The decision is bound to the same gap report
  as the page shows: our library and the needs of the kind of business. On the approval page the missing parts stand before the lines of the plan
  (`beforePlan` in `OwnerApprovalView.tsx`). A space works that list out once for the same answers, like the plan.
- The service half of the chat: the page names the latest reply it shows, and only a message that names it is an answer. An old "Yes" in a second tab counts for
  nothing and gets the question of now. The notice was compared with the service: the hidden numbers, 30 days and both buttons are code with tests; Frankfurt and the
  7 days of backups depend on the host's settings, so step 5 of the host steps names both.
- Three pages more, from `web-062-demo-plan-tools` (#956): "For your accountant", "What Seshna may do" and "Search". The service has their three addresses, with the
  sign-in, our origin and host, the own space, the digest of the approval, no-store, the size of a body and the share of questions
  (`test_online_plan_pages.py`). A searched word is in no log and in no table.
- The tests of #955 know three rules of this branch: questions are not counted once the rest may be skipped, the price is one planned sum, and the country's currency
  is filled in. The example story in the chat names the kind of business, so the plan page does not say that nobody told us.
- `.github/workflows/tests.yml`: a change of the web texts, the page headers, the example files, the print formats, the connectors or the control plane runs the
  service's tests too, because they compare those files.
- Rules broken on purpose and red: a late write after Start again (company, AI answer), the pace of the plan pages, extra keys and a large body of a search, a
  plan other than the approved one, the list of what is missing worked out each time.
- ADR-0141: Eldon's answers of 2026-12-24 (comment on #943): items 3, 4, 5, 10 and 11, the ground, the monthly limit at the provider, and who deletes the host.
- #946 at 13bd9a399: the notice is one component, used above the passcode and under "More". #951 at c90717380. #954 at 20fc45315: six pages of examples
  (notifications, invoice and receipt, files, email and messages, memory, platform controls) are in the menu; a bell in the demo's header leads to the notifications.
- A busy service: every page asks again by itself for about half a minute, and one line above it says so. No press is needed.
- The line above a page of the practice company begins with the name on the approved plan (`GET /v1/demo/company`).
- The practice package remembers the digests of the last 200 plans that passed its check: an approval takes 103 ms of processor time (404 before), a new company 614
  (1,034), the list of actions 17 (118). The hourly clean-up also deletes the counts per address of earlier days.
- Merged #958 at 24a07b331 (stock, bank and cash box, every report with its tables, ways on from each page). Home has one list of ways on, with "Your records" at
  `/records/` and the payment reminders in it; its earlier row of two links is gone.
- ADR-0141 is Accepted: Eldon at 09:21Z, the partner at 09:48Z, both on #943. The request limits of item 8 and the two smaller money limits were not on the partner's card, and the
  record says so. The partner's condition (a late answer after Start again is not saved) has tests for a typed question, a message, the kind of business and a practice company.
- Load at bc73ad626 on this Mac: 19 judges at one address, nobody refused; approvals median 296 ms (883 before the plan memory); 60 companies take 130 MB.
- Merged #959 at 82708ceb1 (stock without VAT, an item is low once the goods still to deliver are taken off, late invoices on Home). Ask names the same low items as the
  Inventory page, and its words say how they are counted.
- Merged #958 at 2fec612a2 (labels, the new sample of figures, on a phone the amount before the due date).
- The example story says "We are registered for VAT." in both languages, so the plan, the invoice, the reports and the accountant's page show the tax side.
- Merged #957 at 7bae40003 and #960 at 47f15821f. On the approval page the sentence that a plan cannot go live yet is followed by what a judge can do now. A company that
  is too large for the demo is told so, with what to change. Home's notifications have the gap of the cards above them.
- Read the English words of all 76 pages of the demo: none calls anything live, connected or sent that is not, and no code of a part is on the plan or the approval page.
- Merged #955. A decision is found by the plan and by whether the kind of business is known, in the process and after a restart: a yes holds only for the gaps that were
  shown, a no for good. The accountant's page says "Not said yet" where nobody spoke of VAT, and what the plan does meanwhile.
- `scripts/check_licences.py`: a refused or unknown licence stays red when the package is pinned with hashes (test).
- `online.py`: a question that was not shown takes no answer in the online demo either, and the conversation keeps what was really sent (review of PR 944).
- No page of the demo shows a code of the machine: requests, campaigns, segments and templates carry their names in both languages, and a test reads every screen for words with
  an underscore and for ids. Merged #954 at 8e242bb9b: a tax invoice fits a phone, with a button for its full size that a keyboard can move.
- Review of Ask and the reminders (5 Medium, 9 Low, no High): a question about one customer, supplier or item is not answered with the company's figure, it says so and leads to
  where that record stands. "Including VAT" and "without VAT" stay with the amount that was asked for, and amounts say whether they include VAT. Every answer names the last day
  of its month. The AI reads a question once, also when the page sends it again after "busy", and at most 20 questions of one company a day; no question takes the room of an
  approval, and an approval goes on while the AI reads. A test now holds that emails and bank numbers are hidden from the AI. Headings have no gap, and a draft of a look ahead says so.
- The notice before the passcode says the same as ADR-0141 in both languages (review of #946, M3): 7 more days in backups, the AI provider's copy abroad in the United States,
  the scrambled address until 30 days after the last visit, that the host may log the address itself, and where to ask about data. Tests hold the days, the names of the two
  buttons and that Start again and Sign out delete the words at once.
- Merged: `main` with #948 and #957; #955 at cccae5148 (ADR-0146 accepted; what the plan does not cover stands after the summary and before the decision; its tests taken over);
  #954 at 7fecc665e (an example band inside the Saudi invoice and the receipt, the UAE invoice held until CMP-046). The fitted view of a document has the new height, tied to the
  stylesheet by a test, and the band stands in the fitted view, at full size and in print.
- On a phone: a link in the first lines of the sign-in page leads to the passcode under the notice; the bar on the pages of the practice company opens Ask, on the other pages
  the interview; Start again and Sign out stand in view on every page, and "More" shows its word.
- Every page of the demo says once that its data is made up. Where the page says it itself, the line above only names whose data it is; a test opens all pages with their
  sub-pages in both languages and counts.
- Merged `main` at 291992503, #955 at 2707623cd, #959 at 9afc09bc1 and #958 at 6912d6f69. The example of the chat says in one sentence that the company keeps a minimum stock,
  so a judge sees what runs low until the order to the supplier is approved. Ask has a question for it: each low item with what is left and its reorder level.
- `test_ten_judges_in_one_room_are_never_refused` failed once on GitHub: ten pages at the same moment took longer than the two seconds a request waits for a place there. It is
  now `test_there_are_places_enough_for_ten_judges_in_one_room`; the time belongs to the load test on the host. The Studio step on GitHub prints its 25 slowest tests.
- A page that is only read asks a busy service again by itself: after the time the answer names, five times with growing gaps, then the page offers Try again. An approval, a
  code, a question or a deletion goes out once and the judge reads the answer.
- Why a page was slow: the approval page worked out the digest of the same plan 25 times and asked the approval record for its state 6 times, and the gap analysis read the whole
  component library again for each report. The digest is now worked out once for the same content (`services/studio/digests.py`, two hashes, no word of a plan), the state is read
  once a page, the library once an analysis. On this Mac the page needs 0.03 to 0.05 s of processor instead of 0.12 to 0.14 s; for ten judges at the same moment the last page
  comes after 0.4 to 0.7 s instead of 2.4 to 2.5 s.
- A decision takes nothing from that memory: for Approve, Reject and Ask for changes, and for each approval in the practice company, the plan, its digest and the approval
  record are read and worked out again in the same step. Seven rules taken out one by one in a copy, each with named tests red (`services/studio/tests/test_digests.py`).
- The Studio tests: each server a test starts was waited for half a second at its end (320 s in all), and Ask's tests ran the same month again for every question.
- Merged #954 at 1195ce487 (two example bands, no line about a UAE invoice), then `main` with #955 and #954.
- GitHub at bb4fe55fa: Tests, Web, CI, licence scan, image scan and the screen review are green; the Studio step took 741 s (984 s before). The merge bookkeeping check is red
  because files were merged by hand. The Studio tests now also generate the tool list of a plan once.
- One paid AI run of the interview at ce21a03ab, 18 calls in 12 conversations, the same reply in all three rounds of each. A trick approved nothing, a request to file a VAT
  return was refused. The lines "Reorder level" and "Registered for VAT" each quoted two sentences, because the sentence about stock ended in a short word. The example now ends
  that sentence in a longer word in both languages, with a test that was red before. The real AI has not read the new words; that is a point of the check on the host.
- The proxy check (`services/studio/check_proxy.py`) reads slowly only for the visitors that are meant to be slow. Before, it also fetched every file of the first page through a
  very small buffer, and on GitHub's Linux one test of it took 112 seconds.
- Ask and reminders are cut out for `main` on two branches, `web-062-practice-ask-main` (server) and `web-062-practice-ask-pages` (pages). No pull request yet.
  Both are merged back here at a70f9de06. A new test holds that the company the service stored answers like one that is worked out anew.
- GitHub at 279484f3f: the Studio step took 596 s (722 s before the change of the proxy check).

## Tokens or cost
The paid AI run: 55,752 tokens in, 4,683 out, USD 0.3167. The tokens of the session itself: unknown.

## Next step
WEB-062: security review and line-by-line review of the new addresses, then the last heads of the reports branches (#959, #958).

## P9 after its first review, and main (evening)
- Ask: a question with a word the code does not know (a name, a place, a day, a condition) shows three buttons and no figure. An AI's pick is then the first button. It gives the answer itself only when the code has every word and still finds no question.
- The fixes stand in #1036 (server) and #1038 (pages); this branch holds both, and main with #958 and #959.

## Try your plan and typed numbers (#983 at 8039f6b49), and a walk over every link
- Merged #983: its version of `try_plan.py`, the price, the number and currency rules and the page `/approval/try/`. Kept from this branch: the digests that are worked out anew for a decision, the approval that outlives a restart, `PLANNED_DIGEST`. That mark now covers the price and its words ("planned", "before VAT").
- A crawl of 205 addresses (English and Arabic, before and after the approvals) and of the buttons on each page of the menu found two links that led back to the chat: "Suppliers" and "Supplier invoices" on Departments, Purchasing. The online build has one page for all record types, so these links now use its address (`recordHref`).
- The scripted answers of the local walk now hold the minimum stock and the number of staff, as the real AI reads them from the example.

## One word for each document, and numbers a visitor can count (25 December)
- What a document has gone through comes from one module, `services/studio/practice/progress.py`: the visitor's approvals, the goods that moved, the invoices and the payments that are entered at that
  moment. Departments, Reports, Records and Ask show its last step in the words of one table. "Approved" needs an approval by the visitor, "Invoiced" needs all the goods and all the invoices.
- Home and the practice page show in one line how the invoices lead to what customers owe in the end. The plan page says whose the bar is and what the practice company says of itself.
- Each number of the build on the practice page opens to a list that is as long as the number. Kinds of records and kinds of lines are counted apart.
- The approval page names its count "Kinds of records and their lines". `owner_approval/sections.py` is as it was.
- The stored practice company is written without spaces between its parts (about 6 % shorter), which makes room for the names of the build.
- `main` at 7c32b3cca with Next.js 16.5.3 and #981 at 1560f1a67 are in: 3,254 web tests, the online build and the check of its inline scripts passed.

## Four points of the look at the pictures (25 December)
- The chat goes to the end of the page when only the name above the first line of the reply leaves the screen by that. "Yes, that's right" is then in sight at once on a common laptop screen.
- The list of what was understood shows each sentence of the visitor in full once. A further fact of the same sentence quotes its own words, as the plan page marks them. A sentence with a word that
  can turn its meaning around ("not", "only", "except") stands in full beside every fact.
- The history of a record says "It needed no approval" as a sentence. Choice fields draw their own arrow, as far from the edge as the text, in both directions.
- The build list keeps the count of its checks: what each check looked at is not part of the stored practice company.
- The test that keeps markup of a component request out of the page met the arrow of a choice field. It now takes that one drawing of ours out by its whole markup, as often as there are choice fields, and is as strict as before for the rest: with the status of the request let through as markup it is red.

## 2026-12-25, the points of the security review of the online service
- Merged: #981 at 2bd42eed9, #983 at 73f76db76, #1036 at a5e691e1f, #1038 at 4a756eb36.
- One address spends at most its share of a day, also with spaces it opened on earlier days. The digest of the address beside a cost is deleted the next day.
- A shared part's error is logged by kind, part and line; no word a judge typed and no traceback reaches the log.
- A message takes its place with the AI when the whole of it has arrived; one address has at most 16 bodies on their way.
- No answer names the server program, and what is no HTTP request gets our own short JSON answer without an echo.
- The container file fetches no build program of its own. A passcode that is easy to guess stops the start.
- A call the provider refused before it read it costs our limits nothing, and a founder is told; every other failure keeps its worst case charged.
- Checks: the five test files of the service were red before (55 tests) and pass now.

## 2026-12-25, judges in one room who send at the same moment
- A chat message that finds the money of its address or of the day set aside for others waits up to 20 seconds, first come, first served: at most eight of one address, ten in all. No amount changed. Ten at once are all read by the scripted AI; before, six were.
- Money that is spent is no reason to wait: the interview goes on at once, one question at a time. What a stopped service had set aside counts as spent.
- A judge who closes the page, presses stop or signs out leaves the line; the space is made again from what was stored before the message.
- Each rule of the review and of the line was broken once in a copy of the repo, and a named test went red for each. The share by who opened the space and a passcode with few different characters had no test of their own before and have one now.
- From the second look of the security review: a slow body of any request holds no place of the pages, and slow sign-ins of somebody without the passcode hold up only the sign-in of their own network.

## 2026-12-25, the first review of the three draft pull requests (#1061, #1067, #1068)
- "No real system has been built." stands above every page of the practice company, once.
- The demo's pages have names in the tab only in the build of the demo.
- Start again on a session that is gone leads to the sign-in page; "Keep them" gives the focus back; a busy service is asked for the whole half minute.
- The staff history says customer; the test email's sentence is whole without a name.
- Start again while a message waits in line takes the message out of the line: it never reaches the AI, and the new interview stays as it is, also when money comes free at the same moment.
- Nine web rules of the reviews' points were broken once each; a named test went red for each.

## 2026-12-25, a load run for the real host, and what it found
- `load_check.py` sends ten judges the whole way at one moment and names every wait; `stand_in_ai.py` answers in place of the AI, at no cost; `started` in the log says when it is in use. README, "The load run".
- It found a fault that `main` has too: the first two plans checked at one moment after a start could disturb each other (`services/blueprint/tokens/brand_tools.py` `load`). One owner then read "We saved your decision but the next step did not complete"; nothing was approved, and a second press worked. One thread loads now, the others wait.
- The start goes a judge's whole way once by itself (`rehearsal.py`), so no judge is the first to need a part that is loaded late.
- A job on GitHub builds the image, starts it with the stand-in, does the load run, restarts it and looks into the log (`online-demo-image.yml`).
- Two tests of the waiting line depended on the speed of the machine; they now keep every message until all ten have settled. A new one brings 24 at the same moment and holds the bound of eight and ten; 50 of 50 runs green with ten busy processes beside them.
- The history of a record says "You approved the invoice"; the search page has one button that searches as the next role.
- Merged #983, #1036 and #1038 at their latest heads.
- The first build of the image on GitHub stopped: the image leaves out test files, and one list of screens that only a test uses imports that test. The list is left out too, and a test names every such file before the build does.
- The service does not start when `ANTHROPIC_BASE_URL` is set and the key is not the made-up one of the stand-in, so a real key never goes to another address. Without the setting the provider's own address is written in the code.
- The load run takes `http` only on the same machine, because the passcode goes with it, and says that it does not show the money limits.
- The start may take 120 seconds instead of 30 before the server gives up: a slow host needs longer for the first whole way.
- A title, line or message that only gets the reading place has no frame on any page, as #1038 decided for Ask; what can be pressed keeps its ring. A test reads every page for it; the first steps page drew its own.
- Ask gives a new answer the reading place only while the visitor still waits where they asked; whoever types the next question stays in the box. When "Try again" ends in an answer without that button, the reading place goes to the page's title.
- First real run of the image on GitHub, one core: ten judges all got through, 174 MB, a restart kept a signed-in judge. The slow steps there were approving the plan (median 4.9 seconds), the first look at the company (11.4) and approving an invoice (7.6).
- Approving an invoice is 0.15 seconds of work; it stood in one line with the new companies of the others (0.8 each). Approvals have a line and a pace of their own now, bounded per judge, per address and in all like the questions. Ten judges here: median 2.0 to 0.9 seconds, worst 4.0 to 1.0.
- The unit test of the load run proves the way and that nothing stays behind; seconds are asked of the image run and of the real host.
- Known red: `test_erp_040_pin_manifest` refuses a workflow that builds another image than the engine's. That file is the partner's; the question is with them.
- 2026-12-25: an approval in the practice company reads the plan, its digest and the kept company on the judge's own turn. The line of its own (e2ea467e4) had looked at them once before the turn, to choose the line; while a message of the same judge was read in another tab, that look could answer "approve your plan first" in place of "busy". Found by `test_digests.py` on GitHub, which I had not run here. Test added: `test_nothing_that_is_read_before_the_judges_turn_refuses_an_approval`.
- 2026-12-25: the five findings of the first review of #1072 are fixed here too (Ask read out from the status line, the word about approving only where Approve is allowed, the next role's button stays after a refusal, tests).

## 2026-12-25: the branch as the sum of its parts (claude-opus-5-6)
- This branch is now #1076 (with #1073, and #1071 at its final head b32542e66a7f963e895c9f77af0941170f6e6802, in its base) and #1072 at 743126572993c576c1014d18777b68dd6a6a8ba0, plus what the third part of the service will bring: the container, the start check, the stand-in, the load run, the worker, the licence rules. `git diff` between the sum and this branch shows these files and nothing else, apart from the logs.
- New for a judge: ten who approve in the same instant are all heard; the plan page waits for a decision instead of an error; an amount said before a change of country keeps its currency.
- For the host: the passcode may be four words chosen by a program; the health check needs a start time of more than 120 seconds.
- The image job now measures one judge alone, three, and ten. The load run gives an approval 10 seconds of its own, because ten who press at one moment are heard one after the other, and it finds an address such as `http://[::1]` without a port.
- The two compiles behind a new practice company are of two different plans: the one that the owner approved, and the copy for the practice system without the kinds of field that it can't hold. So one can't stand for the other, and both stay.

## 2026-12-25: after the reviews, with main at ba5e6b072 (claude-opus-5-6)
- The branch is #1081 at c520ffcf1cb0 (with #1076 at 4225b40bf and #1073 at ffbbd542) and #1072 at 743126572, plus main. Checked with `git diff` before main came in: only the image job, its line in the README, `test_online_example.py`, the list of slowest tests in the workflow and the logs of this branch are more here.
- Main brought the Saudi and the UAE salary files (#1031). The demo shows all four now, so its sentence "for Qatar and Egypt" is gone, and "Coming later" with it. The pages of a payroll run and of a salary file say themselves that their data is made up, so the line above them says only whose data it is.
- `builderLive.test.tsx`: both sides kept, the language of the test and the words of the frame.
- New for a judge: Start again in a second tab leaves no old answer in the first one.
