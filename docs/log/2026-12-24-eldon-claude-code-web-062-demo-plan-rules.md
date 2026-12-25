# Session log: web-062-demo-plan-rules

Date: 2026-12-24
Author: eldon
Tool and model: Claude Code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Part P7 of the online demo, cut out of `web-062-online-service` onto `main` (f36f1c428): "Try your plan" on its own page, the one planned price, and limits with a fraction. The final state of the code was taken over and changed where it is named below.

## Files touched
- `services/studio/try_plan.py`, `apphost.py`, `decide.py`: `POST /v1/discovery/try`, answered only for the plan the owner approved.
- `services/studio/planned_price.json`, `review.py`: the planned price, AED 2,000 a month in every country, behind the page and the sealed approval.
- `services/discovery/interview/apply_answers.py`: a number with a fraction goes to a person instead of into the plan.
- `services/studio/origins.py`: the currency never wraps away from its number.
- `web/app/src/approval/{tryOrder.ts,TryPlan.tsx,TryPlanPage.tsx}`, `web/app/src/app/(app)/approval/try/page.tsx`, `demo/NextSteps.tsx`, `ownerApproval.try` in both message files.
- `web/app/src/blueprint/{summary,format,types}.ts`: a limit as text keeps every digit; no currency without an amount.
- `services/studio/README.md`, and tests beside each part.

## Changed against the demo branch
- Limits: typed money (ADR-0084) is read exactly and only in the company's currency; a float, or money for a percent, is an error. Before, only `value` was read.
- The limit is shown with every digit that is compared.
- Two roles with one name show their id.
- "Try your plan" has its own page, because `LiveApproval.tsx` is being changed in `web-062-phone-approval-plan`. The page says once that what is typed is an example.
- Left out: the report components in the gap report, `buildState` on the draft, the card inside the approval page.

## Decisions
- The planned price stays as Eldon typed it; he will revisit it. No new decision here.
- Founder question, in the pull request: whether an owner's own limit with a fraction should go into the plan as typed money. Today the plan keeps the usual limit and names the owner's as open.

## Checks
- Python, touched files and their neighbours: 542 passed; VAT, free text and practice company: passed. Web: 1,368 passed in 58 files, `tsc`, eslint, token, right-to-left and variable checks.
- Each rule taken out in a scratch copy: 45 changes on the server, 29 in the web app, each turned a test red. Six had no test at first (comparisons other than "more than", length of the typed text, action of a rule, smallest limit, missing origin, second press); the price of the read-only view and the owner's own currency had none either. All eight have one now.
- One of these new tests was wrong at first: it typed a currency in the chat, which only the AI reads. The full run showed it; it now sets the answer itself, and the check was repeated.
- Pictures with the real host and made-up answers, Arabic 375 and English 1280, before and after the approval.

## Prompt
Sub-agent brief from the coordinator: bring "Try your plan", the planned price, limits with a fraction and the open Lows of the last review of #957 to `main` as one draft pull request; exact decimals only; tests at, just under and just above a limit with a fraction for SAR, AED, EGP, QAR; every rule taken out turns a test red; do not touch `OwnerApprovalView.tsx`, `Approval.module.css`, `LiveApproval.tsx`.

## Tokens or cost
Unknown.

## Next step
WEB-062: review by another model, Eldon's line-by-line review (limits are Tier 3), the partner's review. After `web-062-phone-approval-plan`: the points listed in the pull request for the three approval files.

## Second round, after the read by Claude Sonnet 5.6 at 45678a27b
That read recalculated 166,089 answers of "Try your plan" (0 wrong) and gave RULES 42 PASS. It named three medium and eight low points; all are in this round.

- **A typed number is never guessed.** "7,5" was read as 75 and "1000,50" as 100,050 (`extract.py`; so on `main` until now). Commas now stand only between whole groups of three, a dot before the decimals. Any other form gives no number: the chat says how to write it and the question comes back, with the AI, with the AI down and without it. A number glued to letters ("1,000SAR", which was read as 1) and a dot before exactly three digits ("50.000") are asked again too.
- **A limit with a fraction becomes the whole number below it** (1,000 for 1,000.50; 7 for 7.5; 0 for 0.5), so the plan is never looser than what the owner said. The line stays open for a person; the chat, the list of sources and Try your plan name both numbers. Before, the plan kept the usual 50,000.
- **The sealed quote and the page say the same.** The quote said "No VAT applies" in all four countries, was marked incomplete, and listed six reports to be priced by hand. The six reports are components on `main` (BPL-073); the gap report now reads them, so they are part of the plan and of its price. What another kind of business misses has no price, in the quote and on the page.
- Low points: a limit is named only where one number is the whole truth; the field is locked while the host answers; the sources come with the answer; only a wrong number is an error of the field; Persian digits, the Arabic comma and "at most two decimals"; the example line stands in every state of the page; the link to the rules lands on them (`LandOnPart.tsx`; before, the page stayed at the top); tests for the rules that had none.

### Decision
Eldon, 24 December 2026, typed in the coordinator chat and passed on by the coordinator, on the price line: "Yes, before VAT". The page reads "AED 2,000 a month, planned, before VAT", in all four countries, and the quote says that VAT is not included and has not been worked out. The price itself stays provisional.

The question about fractions in the first part of this log is settled for this pull request by the rule above. The exact figure goes into the plan as typed money in the next pull request, as soon as #978 is on `main`.

### Files of this round
`services/discovery/interview/{extract,free_text,apply_answers}.py`, `services/studio/{_paths,apphost,decide,origins,review,try_plan}.py`, `apphost_labels.json`, `README.md`, `web/app/src/approval/{LandOnPart.tsx,TryPlan.tsx,TryPlanPage.tsx,tryOrder.ts}`, `web/app/src/app/(app)/approval/page.tsx`, `web/app/src/components/origins/NotCovered.tsx`, both message files, tests beside each part.

### Checks of this round
- Python: the studio host tests, `test_try_plan.py`, `test_practice.py` and all interview tests, 2,578 in all, pass. The first run had 205 failures in `test_practice.py`: a limit handed over as text stopped the plan. Only a number with a fraction is changed now; that file and `test_apply_answers.py` were run again.
- Web: 349 tests pass (`approval`, `components/origins`, `components/approval`); `tsc`, eslint, token, right-to-left and variable checks.
- The number readers before and after, on 789 recorded owner messages: 6 differ, all codes or file numbers ("3000.1234.5600.003", "file 12.345").
- Each rule taken out in a scratch copy: 33 on the server and 32 in the web app. Two had no test that noticed (a number inside a company name with the AI; no "say so in the chat" where the chat takes no corrections); both have one now and were tried again. One has no effect of its own: without the check that a step is an object, the broken answer still ends in "That did not work".
- The real host with made-up answers in a browser, Arabic 375 and English 1280. The link to the rules lands 85 px from the top with the focus, from the link and after a reload.

### Next step
Another model reads this round (RULES 42 for the new head), then the line-by-line review by Eldon and the partner's review. After #978: the exact figure as typed money, and the points for the three approval files in the pull request.

## Third round, after the read by Claude Sonnet 5.6 at dbf4ce81
RULES 42 PASS, one medium and six low points; all are closed in this round, with `main` merged in (6b64c830f, which has #978, #980, #958 and #959).

- **The AI cannot quote a part of a number.** A quote "5" from "above 2,5" was accepted as 5 %, "50" from "50.000" as 50, and also "75" from a clear "75,000". A place in the owner's text that starts or ends inside a typed number no longer counts (`_places` in `free_text.py`, `number_spans` in `extract.py`), with Western, Arabic, Persian and full-width digits and marks.
- "50 000" and "50'000" are numbers that can be read in two ways, like "50.000": asked again with how to write it. Before, the AI could read "50 000" as 50, and "50 000SAR" was read as 50 without the AI.
- "-5" and "minus 5" are not 5: asked again at a number question, and never taken from the AI for a limit.
- An amount beside another currency word than the company's is asked again (`currency.py`), also when it was said before the country, and when it would change an answer. Nothing is converted. The company's own word is accepted ("1000 riyals" in Saudi Arabia and Qatar). The words are a fixed list: one that is not in it is not noticed.
- The line on how to write a number no longer appears for a registration number, a list ("1,2 and 3") or a name; one that was not read for another reason ("1,000SAR", "50 thousand") now gets a line of its own.
- The list of open answers starts with "the draft does not have them exactly as you gave them yet", which also fits a limit that the draft holds as the whole number below.
- The sealed quote: the sentence of its warning says what the page says (planned, before VAT, no final offer). The code `quote.warning.placeholder_prices`, the quote's status "draft" and the price book's status "placeholder" stay. No file in `contracts/` names them: they belong to the pricing service (`services/discovery/quote`), and the owner approval reads the code (`sections.py`).

### Checks of this round
- Tests first: 78 of the 205 cases in the three touched test files fail on the code of dbf4ce81 and pass here.
- 23 rules of this round taken out one at a time: each turns a test red. Five had no test that noticed at first; each got one. A sixth added nothing beside the others and is gone.
- The number readers before and after on 1,466 sentences with a digit: what differs are codes ("INV-2031" is no longer an amount), registration and phone numbers in groups, and invoice columns, which these readers do not read.
- The approval pages and the lists of sources: 394 web tests and the types pass. No web code changes in this round. The full suites run on GitHub.

### Next step
Eldon's line-by-line review and the partner's review; another model has not read this round yet. #978 is on `main` now, so the exact figure as typed money and the points for the three approval files can follow in the next PR.

## Fourth round, after the re-check by Claude Sonnet 5.6 at 8039f6b4
RULES 42 PASS, two medium and four low points, all on the owner's money limit.

- **A complete number never joins the next group.** "Orders above 75000 100 percent" was stored as a limit of 100. Only one to three digits can open a group ("50 000"); after "75000" a second number is a second number, so the question comes back. A group that cannot be read ("1010 123 456") blocks the answer as a whole.
- **The currency rule is turned round** (`currency.py`): an amount is taken without a question only when what stands beside it is known, which is the company's own currency in its usual spellings, an ordinary word or nothing. A sign, dotted letters ("L.E."), two or three capitals or a group without a vowel ("PKR", "Rs", "KD") is asked, and so is a known currency anywhere in the sentence when the company's own does not stand beside the amount ("..., in US dollars"). One rule for the path with the AI and the one without. Not noticed: a currency name in small letters that is not on the list ("forint").
- The AI can no longer leave out "thousand" or "million"; lakh, crore and billion are read whole. "50·000", "50_000" and "50 , 000" are one number. The dash in "Limit-5000" is no minus.
- New questions on the sample company of the demo, Arabic and English, in four currencies: 0. On 2,024 checks over the texts of the demo's tests, the evals and this repo's tests, what is newly asked are invoice numbers, item codes and IBANs, which are no amounts.

### Checks of this round
- Tests first: 21 parser cases and 4 cases through the host fail on 8039f6b4 and pass here. 33 rules taken out one at a time: each turns a test red.
- 2,109 Python tests pass here: the whole interview, and the chat host with free text, sources, VAT, the new page and typed numbers. The full suites run on GitHub.

### Next step
Eldon's line-by-line review and the partner's review. Then, in the next PR: the exact figure as typed money, and the points for the three approval files.

## Fifth round, after the re-check by Claude Sonnet 5.6 at 2bba6ff4
RULES 42 PASS, four low points. This round changes only the word lists of `currency.py` and one rule, the one on dotted abbreviations.

- Short everyday words beside a limit are ordinary words now: titles (VP, BM, AGM), places and airports (HQ, KSA, DXB), units (kg, pcs), forms of company (LLC, «ش.م.م»), papers and time.
- A dotted abbreviation needs two letters: "أ. سالم" is a name, "L.E." and «د.ك» are currencies, also with a space between the letters («ر. س»). The K of "K.S.A." is no thousand here.
- Codes of the region and of trade partners (KWD, BHD, PKR, LBP and more) are noticed anywhere in the sentence, and so are «جم», «دك», "bucks", "quid" and "forint".
- 33 everyday sentences, among them the ten triggers the reader named: 23 were asked about their currency before, 0 now. The sample company of the demo: 0. Of 2,619 currency phrases that were asked before, only "KGS" is no longer (it is kilograms); 352 more are asked.
- Left as it is, and named in the PR text: with the AI, a currency that only another sentence names. Without the AI, a message with "K.S.A." is asked again as on `main`, because the K may be a thousand there.

### Checks of this round
- The new sentences fail first; 14 of the new words and rules taken out one at a time: each turns a test red. The 65 tests of the typed numbers pass; the full suites run on GitHub.

## Sixth round, after the partner-side model read (Claude Sonnet 5.5) at 7ed322c8
RULES 42 PASS, nothing holds the merge. Two medium and six low points, and one low point of our own reader.

- **A long message of numbers is quick again** (`free_text.py`): the places where a quote may not start or end were looked up again for every place of the quote. They are looked up once and searched by halves. 60 quotes in a message of 4,000 characters: 30.85 s of processor time before, 0.48 s now.
- **No number is rounded** (`extract.py`): one of more than 15 digits is asked again, and the chat says why ("0.99999999999999999" was taken as 1). The product with "thousand" or "million" is exact, and nothing is cut to six places.
- Try your plan: a purchase order rule on a discount alone is an error, as the docstring says, and never "needs no approval". Every answer on a discount says that the amount of the order is not counted.
- Currencies: "cad" is on the list, and «ج م», «ر س» and the other currency pairs with a space and no dots are read like the ones with dots. Initials («م م») and papers («ق م») are none.
- No order limit any more: "5-", "100%", "0551234567", and "PO 12345" without the AI. "PO 50,000", "05" and "5000/-" are still read.
- The wording "the owner says yes to the figure first" was only true for a figure that the AI points at; corrected in the README and the PR text.
- [Q-974](../open-questions.md): the planned price stands as an open question for both founders.
- Left as it is and named in the PR text: the AI may still point at "fifty thousand" inside "one hundred fifty thousand" (the same on `main`); the owner sees the figure and the words beside it before saying yes.

### Checks of this round
- Tests first: 58 of the 484 Python cases in the three touched test files and 3 web cases fail on 7ed322c8 and pass here.
- 32 rules taken out one at a time: each turns a test red. One condition added nothing beside the others and is gone; one rule (a date does not stop the answer) had no test that noticed and got one.
- 30,000 random messages through the code before and after: nothing is read or accepted now that was refused before.
- 1,228 Python tests pass here (typed numbers, free text, Try your plan and its host) and the 71 web tests of the new page. The full suites and the types run on GitHub. No picture was taken of the one new sentence under a discount answer.

### Next step
Eldon's line-by-line review and the partner's own read; another model has not read this round yet. Then, in the next PR: the exact figure as typed money, and the points for the three approval files.

## Seventh round, amounts in words, after the second read by Claude Sonnet 5.6 at 73f76db7
RULES 42 PASS, two low points. One case that was only named so far can be typed by anyone in the demo, so it is closed here.

- **An amount is one number, in digits, in words or in both** (new `services/discovery/interview/number_words.py`). "One hundred and fifty thousand", "2.5 million", "two and a half million", «مية وخمسين ألف» and «مليون ونصف» are read whole. The AI's value counts only when it is the whole amount: 50,000 out of 150,000 is refused, also when the AI quotes the whole sentence. A wording with two readings ("one million five hundred", "50 to 60 thousand", "a few thousand") has no value, and the question comes back.
- One reading for every check of a number against the text: the free text, the answer to one question (`grounded()`, which has the same mistake on `main`), the payment terms in days, the staff band and the place of a currency. The word lists of `free_text.py` are gone from there.
- A product of more than 15 digits ("123456789012345 thousand") is asked again and not rounded.
- A long run "100 000 000 ..." grew with the square: three turns of 60 facts on 4,000 characters took 27.07 s of processor time before and 0.08 s now.
- Found on the way: "two and half a million" left "a million" to be read as 1,000,000. It is asked again now.

### Checks of this round
- Tests first: 115 of the 161 cases of the new test file (without the time tests) fail on 73f76db7, all pass here. 63 amounts in English and Arabic, each with its parts; 800 random amounts written out by a second piece of code, with every part of each as a quote.
- Old and new code on 184,572 checks of the right value in everyday sentences: 6,971 newly accepted, 1 no longer (the old code found 1,000,000 there by multiplying "ten%، hundred thousand").
- 48 rules taken out one at a time: each turns a test red. Seven had no test that noticed at first and got one; one condition added nothing and is gone.
- The full suites run on GitHub.

### Next step
Eldon's line-by-line review and the partner's own read; another model has not read this round yet. Then, in the next PR: the exact figure as typed money, and the points for the three approval files.

## Eighth round, something taken away, after the read by Claude Sonnet 5.6 at 72d0c31e
RULES 42 PASS, one low point that an owner can say every day.

- **An amount with something taken away is never the full amount** (`number_words.py`). «مليون إلا ربع» and "a million less a quarter" were read as 1,000,000; they are 750,000 now, also with the currency between («مليون ريال إلا ربع»). Everything else is asked again: "a million less 50 thousand", «مليون ناقص خمسين ألف», «2 مليون إلا ربع», "just under a million", "50,000 less discount".
- A rule and an exception read as before: "less than 50,000", «أقل من 50000», "50,000 or less", «لا أحد يوافق على أكثر من 50000 إلا أنا», «إلا بموافقتي».
- **A short word that the code does not know right behind a limit is asked again**: "1.5 mil", "1.5 MM", «1.5 م», "50 thou". "2 mln" and "3 mn" are millions. The known words and the codes of other currencies stand in one list each; `currency.py` uses the same codes.
- Left as it is: "above 500 م. سالم" (a title after a number under a thousand) is asked again, because «م» may be a million there. After 50,000 it is a title.

### Checks of this round
- Tests first: 52 of the 96 new cases fail on 72d0c31e, all pass here. Among the other 44 are the wordings that must read as before.
- 28 rules taken out one at a time: each turns a test red. Six had no test that noticed at first: five got one, one condition was replaced.
- Old and new code on 16,265 texts, 8,686 of them everyday sentences about a limit: one everyday sentence is newly asked, the one named above.
- The full suites run on GitHub.

### Next step
Eldon's line-by-line review and the partner's own read; another model has not read this round yet. Then, in the next PR: the exact figure as typed money, and the points for the three approval files.

## Ninth round, a comma or "but" before what is taken away, after the read by Claude Sonnet 5.6 at 51640c43
RULES 42 PASS, two low points.

- "A million, less a quarter", "a million but a quarter" and «مليون، إلا ربع» were still read as 1,000,000. A word of taking away counts now also after a comma, a dash, a bracket, "and" or "but": 750,000 where that is sure, else the question comes back ("a million, less 50,000", "a million except a third", «مليون إلا الربع»).
- An ordinary sentence behind the amount changes nothing: "but we also sell online", ", less goes to Sara", "but 3 branches ask me first", "but one manager can sign", "but 10% discounts go to Sara", "but a million goes to Sara", "less than 50,000".
- "50,000 inc VAT" and "50,000 ex VAT" (also "inc.", "ex.", "exc") are understood again; an unknown short word still leads to a question.

### Checks of this round
- Tests first: 38 new cases fail on 51640c43, all pass here. 19 rules taken out one at a time: each turns a test red; four had no test that noticed at first and got one, and one condition that added nothing is gone.
- The whole table of amounts and sentences of the last rounds, old and new code on 33,535 texts: what differs are the cases above, and "above 50,000, but a half day later", which is asked now because a fraction stands behind "but".
- The full suites run on GitHub.

### Next step
Eldon's line-by-line review and the partner's own read; another model has not read this round yet. Then, in the next PR: the exact figure as typed money, and the points for the three approval files.
