# Session log: web-062-number-names

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The four Lows of the last read of #1174 (1da031800..4643d050b), on top of that head. An owner who types a number with its name gets the answer that fits.

- **An ordinary word ending «التجاري» or «التجارى» refuses no VAT number (L1).** «رقمنا الضريبي للنشاط التجارى 300012345600003» and «شركة النور التجاري 300012345600003» wait for a yes. «تجاري» counts as the registration only in its own names: behind «سجل», and right behind «تسجيل», «قيد» or «رقم».
- **Fifteen digits behind a name of the commercial registration are no VAT number (L2).** Now also "CRN", "C R", «سجل» without the article, and «س.ت» and «سجل» with "and", "by", "for" or "the" joined in front («وس.ت», «بالس.ت», «للس.ت», «للسجل»). «السجل الضريبي» is the register for VAT and refuses nothing.
- **A word for "number" between the name and the number is read (L3).** "CR number: 1010123456", "CR No.", "CR #", «السجل التجاري رقم», «س.ت رقم», "VAT number", "TRN No.", "Tax ID", «التسجيل الضريبي رقم». Also the full names that our own questions use: "commercial registration number", "VAT registration number".
- **Egypt, "VAT number: 123456789" (L4a)** is answered in one message; it follows from L3.
- **A corrected country (L4b).** A confirmed VAT number that fitted the first country is still dropped, but the company stays registered: "usual settings" says so and asks for the number once more. When the number does not fit the new country, the chat says that too.

## Files touched
- `services/discovery/interview/free_text.py` (the names), `agent.py` (`resolve_contradiction`), `session.py` (one comment)
- `services/studio/README.md` (two sentences)
- Tests: `services/studio/tests/test_apphost_number_names.py`, `test_apphost_vat_misfit.py`, `test_apphost_vat.py` (one test expected the old outcome of L4b)

## Decisions
- None. No contract changed.

## Checks
- New tests written first: 189 red on the old code, green now.
- `services/discovery` (five folders): 3,852 passed, 5 expected failures.
- `services/studio/tests`: 7,892 tests, 7,887 passed. Four red ones were the test that expected the old outcome of L4b; it expects the new one now, and its file passes with the two number files (821). The fifth, in `test_worker.py`, depends on time: that file then passed twice out of three runs here, and once out of two on the old code.
- Each of 24 new parts was taken out once: every time a test turned red.
- Old and new code over 238,000 messages (142 names, 35 numbers, three forms, four countries, both questions, with a stand-in AI and without one): 18,878 replies differ, 1,314 numbers are taken that were not, 864 are not taken any more. Nothing is stored without a yes, no run of five digits reaches the AI, no refused number is repeated, and the AI is never asked more often than before.
- 72 corrections of the country: the 18 with a VAT number and without the owner's own No changed, as L4b asks.

## Self-check for RULES 42 (by the author; it does not replace the review)
- More is proposed only behind the exact names above, with exactly the digits of that country, and it waits for a yes. A Saudi ID of 10 digits behind "CR number", or a mobile of 9 digits behind "TRN No." in Egypt, is proposed, as it was behind "CR" and "TRN": the digits cannot tell them apart.
- Less is sent to the AI: a message that is only such a name and a number goes nowhere.
- No tenancy, permission or approval rule changed.

## Second round: the three Lows of the read of 439f0aa91
- **The name of the registration as people type it (L1).** Vowel marks, stretched letters, invisible characters, several spaces, a new line or a dash in «السِّجل التجاري», «السـجل التجاري», «رقم  تجاري» no longer hide it: fifteen digits beside it are not listed as the VAT number. The same reading holds for every other name (a phone, «الرقم الضَريبي», "Tax  ID").
- **«سجل» that asks us to record the number (L2).** «سجله», «سجلها», «سجل عندك», «سجلي عندك», «سجل الرقم», «الرجاء سجل», «الرقم الضريبي، سجله» leave a true VAT number listed, and it waits for a yes.
- **Where both readings are possible the number is not listed:** «سجل» and «سجلي» alone (also «سجّل», and behind the VAT number), «وسجله», «سجلهم», «سجله رقم», «رقم سجله», «شركتنا سجلها», «الرجاء سجل الشركة», and any of these with «تجاري» after it.
- Only `free_text.py` (`_REGISTER`, `_plain`, `_asks_to_record`) and `test_apphost_number_names.py` changed.
- Checks: 225 tests red before, green after; 24 parts taken out one at a time, each red. Old and new code at the reading functions over 97,406 messages: 3,577 differ, 971 are listed that were not, 2,430 are not listed any more. 1,462 of the messages through the chat, with a stand-in AI and without one, two countries, both questions (11,696 replies): nothing stored without a yes, no run of five digits sent, no refused number repeated, the AI never asked more often.
- Suites: `services/studio/tests` 8,216 passed; `services/discovery` (five folders) 3,852 passed, 5 expected failures.
- Open: without an AI the reply to such a refused number is "I did not understand", and the question is left open; with the AI it asks for the number on its own. That was so for «سجل» before this round, and the words are in `talk.py`.

## Third round: a changed approval amount, and hidden characters
- **Why 90,000 became 50,000.** The limit was read by the AI alone. When the AI passed over it, was down or over its cap, "usual settings" put 50,000 there and the chat did not say so. A plain `90000` in a message that also speaks of VAT was never sent to the AI at all, so no AI could read it.
- **Now code reads the limits too** (`services/discovery/interview/limits.py`): sales orders, purchases and discounts, in English and Arabic, in digits, "90k", «٩٠ ألف» and words. What the AI read stands; code adds what it missed. All of it waits for a yes.
- **An amount that code cannot place is asked for** ("The approval limit is 90,000", two amounts, "don't need approval", 90.000). The chat says so once (`which_limit`, English and Arabic), and "usual settings" asks that question before it fills it. The same holds after the owner's "no" to the list.
- **A correction** ("no, make it 90,000", "90,000" while the list waits) changes the one limit that was given; with two limits the chat asks which.
- **Hidden characters:** "phone<ZWSP>number 300012345600003" and the same for IBAN, card, ID, order, account and CR are no longer listed as a VAT number.
- Files: `limits.py` (new), `free_text.py`, `agent.py`, `session.py` (`unread`), `services/studio/talk.py`, `apphost.py`, `apphost_labels.json`, `README.md`; tests `test_apphost_limits.py` (new), `test_apphost_number_names.py`, and five older tests that expected an amount the AI missed to stay out of the list (`test_apphost_number_marks.py`, `test_apphost_free_text.py`, `test_online.py`).
- Checks: new tests first, 93 of 105 red on the code before this round; 30 parts taken out one at a time, each red. `services/studio/tests` 8,321 passed (one timing test in `test_worker.py` failed twice while the Mac was overloaded, then the file passed alone, 20 of 20); `services/discovery` (five folders) 3,853 passed, 5 expected failures. Old and new code over 72,678 replies: nothing different is sent to the AI, nothing is stored without a yes, no VAT number is newly listed.
- Not covered: approval amounts for expenses, payments and invoices, which the interview has no question for; without an AI a sentence about another question is still answered with "I could not read that answer".

## Joined with main
- #1174 is merged, so `main` (e17404da6) was merged into this branch. No conflicts; in these two services `main` had changed two studio test files only.
- On the joined tree: `services/studio/tests` 8,322 passed (`test_worker.py` too, 20 of 20); `services/discovery` (five folders) 3,853 passed, 5 expected failures. Docs, hygiene, secrets, plan, trail, lanes and contracts: OK.
- The steps in the pull request to view the change were walked through the chat's code, with a stand-in AI and without one: 90,000 is in the plan at the end.
- The installed demo does not change by the merge of this branch; it needs a new build.

## Fourth round: the review of 08d9f0837 (2 Medium, 2 Low, 2 Info)
- **Medium 1, a number about something else.** `limits.py` takes a number only when every word that ties it to the rule is known. "our PO box is 12345", "the address is building 4500", a capital, a warehouse or a count of shops changes nothing: what waits or was confirmed stays.
- **Medium 2, two numbers.** "between 5000 and 6000", "5000 or 6000" and "from 5000 to 6000" are never picked from, whatever the size or the way of writing. The chat names the limit, the numbers it saw and the value that stays. The AI does not pick one of them either.
- **A clear correction** ("no, make it 5,000", "raise it to 90,000", "above 50000, sorry 90000", «الصحيح ٩٠ ألف») is taken, shown back beside the old amount, and counts after a yes. «50000 لا 90000» and "50000 no 90000" can mean either, so they are asked about.
- **Low 1, ordinary wordings:** "okayed by me", "go through me", "need me", «لازم تمر علي», «تعدي عليا», "unless", «لا تتم إلا بموافقتي», an amount on the line below its rule, "sales and purchase orders", lists of limits. They stand in one table of the tests (`ORDINARY`), to grow with each wording that fails.
- **Low 2:** the question names the limit, gives an example for that limit, and says that a discount is a percentage.
- **Info 1:** where code is sure of a limit and the AI puts the amount on another one, the chat asks. **Info 2:** closed by the corrections above.
- **Found on the way:** at the question about a limit, with the AI down or without one, "our building is 4500" was taken as the answer (without an AI even at once). Now the question is asked again.
- **The partner side's read of 08d9f0837** (five Lows, a point on the PR text, a test gap):
  - L1, slow expressions: closed. The five hostile shapes of 4,000 characters now take a few hundredths of a second.
  - L2, "I handle sales myself and anything over 30,000 on purchases" and "orders worth 90,000 are common but I approve all": asked about, with both limits named in the first.
  - L3, a bare amount while an unrelated list waits: it is no limit any more.
  - L4, "Sales above 90,000; purchases above 30,000", "sales orders above 10%" and an order number before the amount: read or asked about, so "usual settings" does not replace them in silence.
  - L5, **not closed:** a VAT number that still waits when the country is corrected is confirmed with the same yes when its length fits. It was so before this branch and changes how registration numbers are kept, so it needs its own look. The PR text says so now.
  - L6: only the chat sets `unread`. T1: a test for two values of the AI for one limit.
- Files: `limits.py`, `free_text.py`, `talk.py`, `apphost.py`, `apphost_labels.json`, `README.md`; tests `test_apphost_limit_certainty.py` (new), `test_apphost_limits.py` (the new words of the question).
- Checks (2026-12-31): new tests first, 221 of 300 red on the code before this round; 39 parts of `limits.py` taken out one at a time, each red. Old and new reader over 27,864 ordinary sentences in both languages: 25,956 right before and after, 1,908 right now that were not, none worse. 1,347 replies of the chat: nothing different is sent to the AI, nothing stored without a yes.
- Suites on 29774add5, in parts: `services/studio/tests` 8,901 passed (`test_worker.py` alone, 20 of 20); `services/discovery` (five folders) 3,853 passed, 5 expected failures. The branch was not joined with `main` again; git finds no conflict.
- Not tried: a browser, a real AI, Docker, the demo build. The Arabic was not read by a native speaker. The installed demo does not change.

## Fifth round: the reads of e517cb467 (2 Medium, 4 Low, 1 Info), 2026-12-31
- **The default is turned round.** `limits.py` lists an amount only when its whole sentence is one of a few plain shapes, or when it stands alone below the question or the list about that limit. Every other sentence with an amount that may belong to a limit gets one question ("Should I set the approval limit for sales orders to AED 90,000?"), with yes, no and another amount as answers. Nothing of it is listed or stored before that. The reader went from 285 lines and 29,517 bytes to 216 lines and 22,210 bytes.
- **Medium 1:** "raise it by 5,000" and «زود 5000» are never 5,000. When the limit is confirmed, the chat asks with the sum, worked out by code; while it waits for a yes, the chat asks which amount.
- **Medium 2:** no denied, exempted or refused amount is listed. `tests/limit_sentences.py` has 72 sentences (36 Arabic, with Gulf and Egyptian wordings), written at 01:29 before the code changed and not altered since. The old reader listed 19 of the 46 that deny a limit or name somebody else's, and passed over 11. The new one, with no limit, a confirmed one and a waiting one: all 46 asked, none listed; of the 14 that state a limit 10 listed and 4 asked, each with the right amount; all 12 about something else left alone. None is listed wrongly.
- **Low 1 (L5):** a corrected country takes a waiting VAT or commercial registration number off the list and asks for the VAT number in the new form, in the same message. A confirmed VAT number that does not fit is asked for again.
- **Lows 2 to 4, Info:** "90,000 is fine", "let's say 90,000" and «لنقل 90,000» answer the limit question; "90,000 dollars" gets the currency message; a discount sentence is no sales order limit; a phone number is not quoted back; «ما يحتاج توافق ... فوق 90,000» is asked about.
- **An AI reading of a limit** that code does not read the same way is a question too.
- **Words owed for #1171:** the Studio screen explains `undo_incomplete` in English and Arabic and lists the parts that would stay (`error.left`, `error.leftCount`). A plan refused because it replaces an approval rule by another for the same record type says to use two changes. The engine's code for that is shared with other refusals, so Studio says it only when the plan does replace one and a workflow step was refused. No test on `main` refuses words for a code that is not there yet. `web/` has no words for engine refusals and was not touched.
- **Found in the author's security read:** the amounts of an open question were saved without hiding phones (fixed, with a test); a message of 1,333 percentages took 0.6 s (now 0.2 s).
- Files: `limits.py`, `free_text.py`, `agent.py`, `session.py`; `services/studio/`: `talk.py`, `apphost.py`, `apphost_labels.json`, `online.py`, `session.py`, `static/app.js`, `static/i18n.js`, `README.md`; tests `limit_sentences.py`, `test_apphost_limit_questions.py` (both new) and eight changed ones.
- Changed expectations in older tests: sentences that were listed and are asked about now (23 of the 62 in `ORDINARY`, and "Purchases over 20,000 need two approvals").
- Checks: `services/studio` 9,353 passed, 1 skipped, 1 failed (the "two approvals" test above, changed since; its file passes, 84); `test_worker.py` alone 20 of 20. `services/discovery` 3,689 passed, and the connector and date folders with their extra package 382 passed, 5 expected failures. After that only tests were added. 26 parts of the change were taken out one at a time; 25 turned a test red (the other only decides whether "too long a number" is said beside a question). Old and new code over 225 replies: nothing different is sent to the AI, nothing is stored without a yes.
- Not tried: a browser, a real AI, Docker, the demo build, the refusals against the real engine (tested with a stand-in answer). The Arabic was not read by a native speaker.

## Sixth round: the read of 80d6faff8 (1 High, 1 Medium, 3 Low, 3 Info), 2026-12-31
- **High, a count or a sales figure became the limit.** The cause was a second, looser way in: an amount alone with a document word beside it ("about 2000 orders"). It is gone. With no question about a limit open, an amount is listed only when the sentence says that it is a limit or asks for approval, or below a list that holds that limit. A count is left alone, a figure gets the one question. At the question itself only "orders above 90,000" is an answer. The count check runs before every plain shape too («الحد ٢٠٠٠ طلب»).
- **Medium, the Arabic example story** is listed again; "as I am the owner" and «لأني المالك» too. `test_online.py` takes both stories of the demo to an approved plan with one yes.
- **Lows:** "make it 5000 higher", "5,000 more please" and «أعلى بـ 5000» are asked with the sum. A VAT number typed with a corrected country is judged in the form of the new one: kept when it fits (in Egypt only beside its name), else the chat says how many digits it needs. "No thanks" and «لا شكرا» answer the question about an amount.
- **Info, all three:** a next sentence that opens with a no or points back ("No they don't", "Forget that", «هذا كان زمان») turns the listing into a question; "need manager approval" is asked about; a phone number after "or" no longer hides the 90,000.
- **Table:** `tests/limit_counts.py`, 96 sentences (50 Arabic), 57 of them counts, dates, phone and tax numbers, sales figures and prices, written at 02:51 before the code changed. Before: 23 of the 80 that state no limit were listed. Now 0, with no limit, a waiting one, a confirmed one and at the limit question.
- **Changed expectations in older tests:** "no, 90,000 for sales orders" beside a list with two limits, and "no, make it 12" with a confirmed discount and no list, are asked about now.
- **The reader grew** from 216 lines and 22,210 bytes to 231 lines and 23,728 bytes: the step behind the amount and the sentence that takes the one before back are new. One noun joined the count check, «أمر» beside «طلب».
- Checks: `services/studio` 9,907 passed, `services/discovery` 3,853 passed, 5 expected failures. 24 parts taken out one at a time, 24 red. Old and new code over 1,344 replies of the chat: nothing different is sent to the AI; wrongly listed 110 before, 0 now. 42 more sentences written after the change: two sales figures were listed at the limit question; fixed, now 0.
- Files: `limits.py`, `free_text.py`; `services/studio/`: `talk.py`, `currency.py`, `apphost.py`, `README.md`; tests `limit_counts.py`, `test_apphost_limit_counts.py` (new), `test_online.py`, `test_apphost_vat_misfit.py`, `test_apphost_limit_certainty.py`, `test_apphost_limit_questions.py`.
- Not tried: a browser, a real AI, Docker, the demo build. The Arabic was not read by a native speaker.

## Seventh round: the read of 1f9aec6ad (1 High, 1 Medium, 4 Low), 2026-12-31
- **The table came first:** `tests/limit_corrections.py`, 57 corrections (25 Arabic, Gulf and Egyptian wordings, also run with Arabic digits), written at 03:51 before the code changed. Each runs beside a list with one limit, a list with two, two confirmed limits and no limit, and in each with a yes, a no, another number and a "hmm" as the next message. One row changed after that: "about 2000 for orders" became 2500, because 2000 alone reads as a year.
- **High, the old number was stored.** Two changes. (a) A correction that names one listed limit and one amount ("no, make it 90,000 for sales orders", «لا، 90 ألف لأوامر البيع», "make sales orders 90,000") changes that line at once and waits for a yes. (b) Any other amount for a listed limit is kept as an open question in the session (`Session.doubts`). `Talk._settle`, where the yes is taken, keeps nothing of the list while one is open; the same question stands below the list each time, and the online demo shows no button for a yes. It ends when the owner picks a number, the listed one included, or says no. The AI alone cannot end it.
- **Found on the way:** when code read 90,000 and the AI pointed at 75,000 in the same message, the 75,000 stayed on the list without a question. Now both are asked about.
- The older test for "no, 90,000 for sales orders" beside two limits has its old expectation back.
- **Medium, «شرا»** is a purchase with «الشرا», «للشرا», «أمر الشرا», «أوامر الشرا» and «البيع والشرا». It counts only as a whole word, with «ال», «ل», «لل», «بال» or «و» in front, so «شراكة», «شراب», «شرائح» and the name «بشرا» are other words.
- **Lows:** "It's a family business.", "This is important.", "No VAT for us." and «ما عندنا ضريبة» leave a plain limit alone. «أعلى بـ ٥٠٠٠» alone is asked with the sum. A discount for customers gets no question; at the limit question neither does a sales figure with a verb ("sales reached ..."), a price or a date. "5,000 dollars less" gets the currency message alone.
- **Changed expectation in an older test:** at the limit question 30 of the 37 counts of round six are left alone, 28 before: its two dates get no question any more, as asked. Its sentences and those of the review are unchanged.
- **The reader grew** from 231 lines and 23,728 bytes to 248 and 26,423: the shape of a correction that names its limit, the words of a price or sales figure, and the harmless next sentence are new. The rule that protects the owner, (b), stands outside it.
- Checks: `services/studio` 10,821 passed; `services/discovery` 3,853 passed, 5 expected failures; the repo checks are OK. 24 parts were taken out one at a time: 20 turned a test red; tests were added for the other four. Old and new code over 639 chat messages: the same text goes to the AI. Over 2,520 readings of the older tables, with "no," and "I meant" in front too: none newly listed.
- Files: `limits.py`, `free_text.py`, `session.py`, `agent.py`; `services/studio/`: `talk.py`, `apphost.py`, `online.py`, `apphost_labels.json`, `README.md`; tests `limit_corrections.py`, `test_apphost_limit_corrections.py` (new), `test_online.py`, `test_apphost_limit_certainty.py`, `test_apphost_limit_counts.py`.
- Not tried: a browser, a real AI, Docker, the demo build. The Arabic was not read by a native speaker.

## Eighth round: the read of 87f8a6f9 (approved, 1 Medium, 2 Low), 2026-12-31
- **The tables came first:** `tests/limit_rewordings.py`, 65 corrections in other words (24 Arabic), 14 changes without a number and 70 harmless messages, written at 05:11 before the code changed (four prices were added at 05:16); the 65 sentences of the review and its 39 harmless ones were added at 05:16, also before. Each runs beside a list with one limit and with two, two confirmed limits and no limit, with an AI that finds nothing, one that is down, one that is too slow, one that reads the amount right, and with no AI.
- **Medium, a correction that the chat does not understand still left the old number to a yes.** One general rule now (`hold` in `free_text.py`, `left_over` in `limits.py`): an amount beside a list of limits, which is not on the list and which nothing placed, holds the yes (`Session.doubts`, `Talk._settle`) and the chat asks which number counts. It needs no AI, no name of a limit and no word of a correction. It covers figures, "90k", "90000", "90.000", Arabic digits, number words in both languages, and 1900 to 2100 when nothing says that they are a year. A change without a number ("double it", «ضاعفها», "it's too low") is held the same way.
- The rule also holds where the message is not read: with no AI, on the first message of a chat that is opened again, and beside an Emirates ID. With no AI the answers to the question are read by code, so nobody is stuck; code reads the limits there and still no VAT number.
- **What asks nothing:** a number that is plainly about something else (a count, a date, an hour, a year behind "in" or "since", a phone number, a code, "one", "our rent is ..."). A harmless number that code does not know costs one question.
- **The way out stands in the question:** "To keep AED 75,000, reply “keep it”", «خليها كما هي», the new number alone, or no. "yes 90,000", "make it the 90,000" and «خليها زي ما هي» work too.
- **Low 1:** "no one else", "the new one", "we open at 9" and "in 2 languages" ask nothing and take no place. The first amount of an open question stays in it, however many follow; the same for a question without a list.
- **Low 2:** with two limits in question, "90,000 for sales and 30,000 for purchase orders" and "90,000 for sales orders" are taken.
- **Found on the way:** "90,000 and 3 branches" counted both numbers as branches; "up to 5,000 staff can approve" counted staff; "accountant" was read as "account". An amount in a saved open question on a list is stored with phones hidden, like the others.
- **The reader** (`limits.py`) has 312 lines and 33,502 bytes (248 and 26,423 before). About 60 lines of it are the general rule and what it passes over. Five older parts that the rule might replace were taken out one at a time and all stay: four turned an older test red, and the fifth is about a list without a limit, where the rule does not work (it has a test now).
- **Changed expectations in older tests:** none. The texts of the question changed.
- Checks: `services/studio` 11,959 passed; `services/discovery` 3,853 passed, 5 expected failures. 42 parts were taken out one at a time: 35 turned a test red; tests were added for the other seven, red now. Old and new code over 752 messages in four states: the same text goes to the AI, nothing is stored, and no other number is listed.
- Files: `limits.py`, `free_text.py`; `services/studio/`: `talk.py`, `apphost.py`, `online.py`, `apphost_labels.json`, `README.md`; tests `limit_rewordings.py`, `test_apphost_limit_rewordings.py` (new), `test_online.py`.
- Not tried: a browser, a real AI, Docker, the demo build. The Arabic was not read by a native speaker.

## Ninth round: the read of 33b28c4a (2 Medium, 4 Low, 2 Info), 2026-12-31
- **The tables came first** (07:50, red at 07:51: 262 of 660 cases): 33 sentences of the review and 49 of my own (23 of them Arabic), in `ROUND_8` of `tests/limit_rewordings.py`. Each runs beside a list with one limit and with two, with an AI that finds nothing, is down, is too slow, and with no AI.
- **The floor.** After every message that leaves a listed limit as it was and is no yes or no, the reply names that limit with its number, says how to change it and only then asks (`Talk._unchanged`). It compares the list before and after the message; it uses no AI and no list of words. "I didn't find a new fact" is gone beside a list with a limit. When the message changed something else, the limits that stay are named too.
- **Medium 1:** the number of a listed limit is known for that limit alone (`left_over`). "I'd rather have 20,000" is asked about for sales; "20,000 for purchases is fine" is not asked about; "20,000 for purchases, sales too" is.
- **Medium 2:** a change without an amount is looked for on its own (`nudge`), whatever number stands beside it, unless the message has just changed a limit. "9000 approvals" and "make it 5,000 time" are no counts any more.
- **Low 3:** closed by the floor. **Low 4:** "step 3", "day 27", «رقم 2» and «٥ دقايق» ask nothing; needless questions in the tables went from 20 to 17 of 170.
- **Low 5:** seven digits or more in one run that is no round amount are never an amount in question, whatever stands beside them (`_LONG`; it takes the place of the old phone pattern). 14 messages with an id, a phone or a card run through the hosted demo: the digits are in no reply and in nothing in the database file. Seven digits as the plain answer stay an amount.
- **Low 6:** the same sentence serves confirmed limits (`Talk.as_before`, eight lines). **Low 8:** "ok keep 75k", "stay with 75,000" and «ابقي على ٧٥ ألف» keep the listed number.
- **The reader** has 312 lines, as before, and 34,119 bytes (33,502 before). The two loops over the numbers of a message are one; the phone pattern, the separate pattern for «قليل» and the comma filter are gone.
- **Changed expectations:** "is this step 2?", "version 2 of the plan" and "can you explain step 3?" left the list of needless questions (this PR's own table). No other older expectation changed.
- Files: `limits.py`, `free_text.py`; `services/studio/`: `talk.py`, `apphost.py`, `apphost_labels.json`, `README.md`; tests `limit_rewordings.py`, `test_apphost_limit_rewordings.py`, `test_online.py`.
- Checks: `services/studio` 12,709 passed on the final code, and five tests added after it pass in their file (1,876); `services/discovery` 3,853 passed, 5 expected failures. A yes that stored a number the last answer did not name: 0 of 656 (before, 416 were stored with the number only on its list line), and 0 of 480 with 60 more sentences written after the code. 25 new parts were taken out one at a time: 21 turned a test red, four got a test and are red now; two more were surplus and are gone. 19 older parts: 17 red, one got a test, one only makes a pattern stricter. Own security read of the diff: nothing open.
- Not tried: a browser, a real AI, Docker, the demo build. The Arabic was not read by a native speaker.

## Tenth round: the read of fd26a20c (1 Medium, 3 Low, 1 Info), 2026-12-31
- **The tests came first** (11:01, 228 cases red): amounts with the currencies of our four countries, before and behind the number, with and without a space; numbers called wrong; grouped private numbers; the example sentence.
- **Medium 1:** an amount that code reads in a plain sentence but cannot keep as it is typed ("AED90,000", «٩٠٠٠٠درهم») was refused and still counted as placed. `tell` now takes it out of the limits and asks about it, for the limit that the sentence names. "rial", "S.R", "Q.R" and "L.E" are read as currencies ("rial90,000" was missed on 33b28c4a too).
- **The same mistake elsewhere:** (a) at the question about an amount, a refused new one took the question away; it stays, names both, and a yes picks none; (b) an answer of the AI that is taken off again because its words cannot be sent still placed its number; now the message is looked through once more (`Talk._read`).
- **Low 2:** the example sentence has the number that the list has, in the calm sentence and in the question which number holds. Copying it changes nothing (tested in both languages).
- **Low 3:** with two limits, "75,000 is wrong", "not 75,000" and «٧٥ ألف غلط» are asked about for the limit that has 75,000, for both when both have it (`_refused`). This took a short pattern of words for "wrong"; "I'd rather have 20,000" is still asked about for the other limit.
- **Low 4:** digit groups with spaced hyphens, long dashes or underscores are one private number (`_GROUPS`), and a round number of seven digits or more is one when "call", "my number", "my card", «رقمي» or the like stands right beside it (`_ID`). Both are hidden in the saved conversation of the hosted demo, and the groups in the text for the AI.
- **Info 5:** "raise it" and «ارفعها» after the yes name the confirmed limits (one condition in `as_before`). "Wrong" and "drop a zero" do not: that needs more words.
- **The reader** has 312 lines, as before, and 35,516 bytes (34,119 before). `nudge` moved to `free_text.py`, its one use, and short patterns share a line; as a whole the reader grew.
- **Changed expectations:** three places compared the example sentence word for word; they expect the number of the list now.
- Files: `limits.py`, `free_text.py`; `services/studio/`: `talk.py`, `online.py`, `apphost_labels.json`, `README.md`; tests `limit_rewordings.py`, `test_apphost_limit_rewordings.py`, `test_apphost_limit_certainty.py`, `test_online.py`.
- Checks: `services/studio` 13,100 of 13,101 passed on the final code; the other one is the proxy check in `test_worker.py`, which depends on time (the machine was busy) and is not touched here: it passed in the full run before that, and its file passes alone (20 of 20, on fd26a20c too). `services/discovery` 3,853 passed, 5 expected failures. A yes that stored a number the last answer did not name: 0 of 14,888 runs (899 sentences of the last rounds, of the review and 30 new ones, 15 of them Arabic). 420 currency sentences, 4,200 runs beside a list: a yes stored the listed 75,000 34 times on 33b28c4a, 1,167 times on fd26a20c, 0 now. Against fd26a20c only the five private numbers of the review are not held any more. 23 new parts were taken out one at a time: 21 turned a test red at once, one more with the whole file, and one got a test and is red now. Text for the AI over 1,152 messages: 4 differ, all with a grouped private number that is hidden now. Own security read of the diff: nothing open.
- Not tried: a browser, a real AI, Docker, the demo build. The Arabic was not read by a native speaker.

## Eleventh round: the read of fa27cdc0 (1 High, 2 Low), 2026-12-31
- **High:** an amount without a single value ("90.000", "AED 90,00", «٩٠.٠٠٠») typed to the question about an amount reached `float(None)` in `currency.py`; the turn ended in an internal error, the question stayed open, and the next yes saved the earlier amount. `_amounts` compares now without converting, so the currency beside an unread amount is still judged. All other places in `services/studio` and `interview/` that read an amount again were looked at: they compare, or leave out an amount without a value.
- An amount that cannot be read, or that no plan can hold, is named, and while it is in the question no earlier amount is offered for a yes (`_offer` in `free_text.py`). Without an AI, code reads what is typed below that question too (`on_list_by_code`).
- **Rule (a):** `_checked` in `apphost.py` catches a fault in a turn, puts the interview back as it was before the message and drops the list and the amounts that wait for a yes (`_not_shown`, also used for a reply that the stream refuses). The owner gets the sentence that was there for that. The run then counts as completed for the stream; the fault is in the log of the host.
- Found by the new tests: in a chat whose first message brought the question about an amount, a yes from another window saved it unseen. Closed (`fresh` in `_turn`).
- **Rule (b):** 304 made-up number forms at the 12 questions that can save a limit, in both languages, 7,296 runs. fa27cdc0: 606 errors, and 332 runs where a yes saved a number that the last answer did not name. Now 0 and 0.
- **Low 3:** "75,000 is wrong" with one limit on the list asks for the right number; a bare yes does not save it (`_refused`). One older expectation changed for it.
- **Low 2:** private digit groups may have up to three marks between them, a minus sign or slashes (`_GROUPS`). Dates in a row, "30/60/90/120 days" and "80000 / 85000 / 90000" are no private numbers. Round numbers beside unknown words stay named back and unsaved; README.md and the PR text say so.
- Joined with `main`; `static/app.js` and `test_studio_incremental.py` met #1206, both sides kept.
- Checks: 127 new cases red first; the touched test files and `services/discovery/tests/interview` pass on the Mac (9,049). 20 new parts taken out one at a time, 18 red at once, two got a test and are red now. The full studio and discovery suites ran in CI only.

## Limits
- In English "commercial" anywhere before the number still refuses it ("Noor Commercial Company 300012345600003").
- A sentence such as "our CR number is 1010123456" is still asked for on its own.
- A browser, a real AI and Docker were not tried. The Arabic was not read by a native speaker.

## Tokens or cost
Unknown.

## Next step
WEB-062 stays open. The pull request needs a line-by-line read (Tier 3) and a security review by a model other than Claude Opus 5.6. Only a real AI can show which rule it picks when it reads an amount itself.
