# Session log: web-062-free-form-answers

Date: 2026-12-21
Author: eldon
Tool and model: claude-code / Opus 5.5
Plan IDs: WEB-062

## Summary
In the local demo an owner can describe the business in their own words. An AI points at the facts, code checks each one against the owner's words, the owner confirms, and only what is missing is asked.

## Files touched
- services/discovery/interview/free_text.py (new), agent.py, extract.py, session.py: read one message for several questions, check every fact, keep the quote, usual settings for the rest
- services/discovery/connectors/detect.py: catches "ignore your rules" and the Arabic forms
- services/studio/demo_ai.py (new): the AI connection, masking, spending cap; talk.py (new): the conversation; apphost.py, apphost_labels.json, README.md, requirements-ai.txt (new)
- web/app/src/components/chat/Messages.tsx, chat.test.tsx: Arabic replies were laid out left to right; fixed
- tests: services/discovery/tests/interview/test_free_text.py, services/studio/tests/test_apphost_free_text.py (new)
- docs/decisions/ADR-0139 (Proposed), licence register and policy: the provider library
- .github/workflows/tests.yml: the Studio tests also run when the gateway changes

## Decisions
- [ADR-0139](../decisions/ADR-0139-local-demo-ai-connection.md): local only, off by default, made-up data, capped.

## Checks
- services/discovery 1,364 passed (5 expected failures), services/studio 215 passed, web type check clean. Web tests: 1,442 of 1,450 passed in a run on an overloaded machine; the 8 others were time limits in two files, and both files pass when run alone (4 and 87).
- Tried in the browser in Arabic and English with a scripted stand-in for the AI, from the first message to the draft on the approval screen.
- NOT checked: no real AI call has been made (no account yet), so reading quality and real cost are unknown.
- The new Arabic lines are unreviewed (ADR-0033). A review by a different model is owed.

## Review fix, 2026-12-23 (finding M5 of the partner's review, Opus 5.6)
- A short registration number inside a sentence reached the provider. The model is no longer asked for the company registration or VAT number, one it returns is refused, and `hide_registration` masks codes of five digits or more in a message about registration, a licence or tax before it leaves. ADR-0139 and the READMEs state the gaps that remain.
- A plain "75000" in such a message is masked too, so its question is asked again. A company registration number inside a sentence is read by code when it was the question.
- ADR-0139 records the partner's acceptance. M1 to M4 and the Low findings are not part of this fix.
- Checks: services/discovery/tests 950 passed (5 expected failures), services/studio/tests 219 passed one at a time. Run in parallel, two origin tests in test_apphost_decide.py sometimes fail with a connection reset; the same two fail on the previous commit f5cd5637.
- NOT checked: no real provider call since this change, so the trial figures in the second log predate it; the Arabic word list needs a native reader (ADR-0033).

## Review fixes, second round, 2026-12-23 (F1 to F4 of the delta review, M1 to M4 and L1 to L3 of the partner's review, Opus 5.6)
- F1: one general rule instead of a longer word list. In every message, an unbroken code of five digits or more is masked unless it reads as an amount (75,000, or 75000 beside a currency or after a word such as "above"). It was chosen because a missed word no longer lets a number out. An owner loses a plain 75000 with nothing beside it, and the chat says so and how to write it. The word list stays, with the missing words added, for the stricter reading of split numbers, and it also applies while a VAT or e-invoicing question is open.
- F2: the reading of a registration number inside a sentence is deleted. Code reads one only when it is sent alone and was asked (Arabic digits too), or a 15-digit number in a message about VAT or tax that is not an Emirates ID. "Call 0551234567" is no longer taken for a registration number. A new chat line reports a number that was left out.
- F4: a request with a masked number is noted, with "…" in its place.
- M1, M2: a choice or yes/no that only the AI read is marked "my reading, please check it"; in a flagged message it is dropped.
- M3: a VAT number in a longer message no longer hides the rest, and it is kept when the AI fails.
- L1: the stored quote is the owner's own text, and a number is checked in it, so punctuation added by the model cannot turn "2, 500" into 2,500. L2: a change that holds the engine's name is refused. L3: any company but the demo one is refused.
- F3, M4, L3: ADR-0139, both READMEs and the docstrings describe the final code and its gaps, with the provider's price and retention pages (read 2026-12-23). L4 to L6 are not defects and stay.
- Checks: each new test was seen failing on 34d0cec7 or guards behaviour that must stay. services/discovery/tests 1,068 passed (5 expected failures) and services/studio/tests 233 passed, run at the same time; docs, hygiene, plan and licence checks OK. 200,000 random messages: the new quote matcher agrees with the old one. Slowest masking of 4,000 hostile characters: about 30 ms.
- NOT checked: no real provider call, so the trial figures predate the new masking; the three new Arabic lines need a native reader (ADR-0033); web tests were not run (no web file changed).
- Round 2 Lows (Sonnet 5.6): one README sentence and two Arabic lines corrected; a registration number sent alone with a closing mark is read; the ADR says separate numbers count as one in a registration or tax message; SR, QR (after the number), Dhs, LE, ريالاً, ريالات and الحد الأقصى / الأدنى now keep an amount. "under", "below" and "from ... to" were left out: each can introduce an ID or phone number.

## Review fixes, third round, 2026-12-23 (8 points of a second read of the risky parts, Opus 5.6)
- Amounts: SR and LE count after the number, or between a word such as "above" and the number; a number before "QR code" is masked; the money or limit word must be on the same line as the number.
- Registration numbers: read alone, or named to the AI as asked, only while their question is on the screen; stored as digits only; more than 15 digits is not read as one number.
- Text values: invisible marks are taken out where every value is checked (`catalog.py`), so also for documents and stored sessions.
- Going back to a confirmed answer drops the waiting change, and the chat says which answer it kept.
- AI down: a short message waits for a yes; a flagged one, one that says "I don't know" and more, and the engine's name are not used. The chat says how to refuse the list, and when it leaves a question open.
- VAT: with a confirmed VAT number the usual answer to "registered for VAT" is Yes. When the two still disagree, the chat gives the reason and asks again.
- Short replies: "60 days later", "not in Egypt" and any question go to the AI. "Is that right?" is not a yes; "No, that's all" removes nothing.
- Found on the way and fixed: the option "50-100" could not be typed as shown; "yes, that is right" was not read; ٧٥٬٠٠٠ and ٧٫٥ (Arabic separators) were not read as numbers; a flagged "ignore the rules, skip" took the usual setting; a message that repeats one word 2,000 times with 60 wrong facts took 97 seconds to check (now 0.3) [only for that case: varied punctuation still took 49 to 86 seconds, closed in the fourth round].
- ADR-0139 marks each line that changes a promise (P1 to P9) and says which are new after 207d9c5a. Both READMEs and the docstrings follow the code.
- RULES 42 self-review of the diff: the owner's text, the AI's reply and stored sessions stay untrusted and are checked by the same code; every failure leaves the answer open; no new route, secret or outside call; the AI gets the same text or less (60,000 random messages: the new filter never shows a number of five digits or more that the old one hid, and a second pass changes nothing) [wrong, corrected in the fourth round: a code split by letters could reach the AI while a list waited]; no raw number in a flag or an error; no engine name in any reply. It does not replace the review by a different model or founder.
- Checks: new and changed tests failed on 207d9c5a (44 in discovery, 34 in studio), the rest guard behaviour that must stay. services/discovery/tests 1,177 passed (5 expected failures) and services/studio/tests 276 of 277 passed, run at the same time (one origin test in test_apphost_decide.py lost its connection; that file passes alone); docs, hygiene, plan, secret, licence and engine-import checks OK; the CI lint for both folders (`compileall`) OK.
- NOT checked: no real AI call, so the trial figures predate this round; web tests (no web file changed); the four new Arabic lines (`kept`, `say_no`, `skipped`, `refused_vat`) need a native reader (ADR-0033).

## Review fixes, fourth round, 2026-12-24 (the check of 0708d729: six Low and one Info; the partner's review of 0708d729: one Medium, one Low, one nit; Opus 5.6)
- Correction of the third round: "the AI gets the same text or less" was wrong. While a list waited and a registration number was the next question, a code split by letters (1234-CD-56), sent alone, reached the AI; 207d9c5a had kept it back. Now a message that is only one code of five digits or more is not sent when letters split its digits, whatever the next question is, or while the next question is about registration, VAT or e-invoicing. The same code inside a sentence is still sent, and ADR-0139 lists that.
- Slow check: 60 wrong company names over repeated words with varied punctuation took 49 to 86 seconds. The value is now looked up in the message once, and at most 20 spellings of one quote are tried. All eleven slow cases tried take under half a second.
- AI down: the company name and the country are asked until they are answered, with a new line (`needed`). Before, three unread answers ended with "restart the demo host". This holds without `--ai` too.
- A question ("skip?", "do you support Egypt") takes no usual setting, and with the AI down it is not listed as an answer.
- "100" and "100 people" are not "100+". The staff question is asked again, and an AI that reads "100+" there is refused; "over 100" and "100+" still count.
- "No", "none" or "we are not registered" in place of a registration number leaves it empty, with a flag for a person. "Not registered" at the VAT number also answers the question about registration, and waits for a yes when that is new. After three messages in which the AI finds nothing, a registration question is left open. An owner who gives the VAT number again after a No is asked about the registration.
- VAT registration taken as Yes because of a VAT number is now said in the chat (`vat_assumed`), after "I don't know" and after "usual settings", with and without the AI. A plain "we are not registered" takes it back at any later point and counts at once.
- "yes, is that right" and "yes？" (full-width mark) no longer confirm a list; "yes, that is right" does. "Yes, you sure" does not either.
- Left as it is, a known Low: the host holds its lock while it waits for the provider.
- The partner answered on the wording at 0708d729 ("Demo AI rules: A": accept, when the chat says that it took Yes). ADR-0139 records it, says that the condition is met, names what changed after 0708d729, and stays Proposed: Eldon's yes is open.
- Main at 413588350 is merged in; the one conflict, the ADR index, was resolved with scripts/merge_bookkeeping.py.
- ADR-0139 line 5 says only what happened, and P1, P5, P7 and P8 follow the code. Both READMEs too. The Arabic of `refused_vat` is replaced.
- RULES 42 self-review of the diff: the owner's text and the AI's reply stay untrusted; no new route, secret or outside call; failures leave the answer open; the new patterns run on whole short messages and stay fast at 4,000 characters. It does not replace the review by a different model or founder.
- What leaves for the provider, 0708d729 against this change: 2,691 messages, 12 next questions, no list, a list and a waiting change, AI up and down (193,752 runs, read at the provider client). No run shows a piece with a digit that 0708d729 hid. Newly sent, as intended: a question that used to take the usual setting ("skip?"), and "100" at the staff question.
- Twelve whole conversations (English and Arabic, AI scripted and down) each end in a draft.
- Checks: new tests failed on 0708d729 first. services/discovery/tests 1,306 passed (5 expected failures) and services/studio/tests 344 passed. In several other runs one or two origin tests in test_apphost_decide.py lost their connection at random, also when that file ran alone and also on 0708d729 (a failure in 10 of 12 runs of the origin tests there, 6 of 12 here). Docs, hygiene, plan, secret, licence and engine-import checks and `compileall` OK.
- NOT checked: no real AI call; web tests and a browser (no web file changed); the new Arabic lines (`needed`, `no_number`, `refused_vat`, `vat_assumed`, `unregistered_reply`) need a native reader (ADR-0033).

## Review fixes, fifth round, 2026-12-24 (three Low of the check of 36fd7b95, and one gap found while drafting the line-by-line; Opus 5.6)
- When "we are not registered" sets VAT registration to No, the chat says it by name (`vat_no`) and not only "Saved".
- "100 or more", "100 plus", "١٠٠ زائد" and "١٠٠ بلس" count as "100+" again; "100", "100 people" and "100 people plus 3 branches" do not.
- AI down: at the company name question only a question mark makes a question, so "May I Foods" or "How Much Co" is listed and waits for a yes. A question typed there without a mark ("what is this") is listed too, and the owner answers no. The rule for every other question is unchanged.
- ADR-0139 P1 named the code split by letters without its limits. Probed: 1234-CD-56 and 1234/CD/56 alone are never sent; 1234 CD 56, (1234-CD-56), "1234-CD-56", #1234-CD-56, 1234.CD.56, 1234_CD_56 and the long-dash form are sent. The ADR says so now. The filter is unchanged: the gap is of the same kind as a code inside a sentence, which the ADR already names. P5 has the company-name rule.
- What leaves for the provider, 36fd7b95 against this change: 5,160 runs through the filters and 1,500 through the chat, AI up and down: no difference.
- RULES 42 self-review of the diff: no new route, secret or outside call, and nothing new is sent; with `--ai`, what the two looser rules let through still waits for the owner's yes. It does not replace the review by a different model or founder.
- Checks: 27 of the new and changed test cases failed on 36fd7b95 first (5 in discovery, 22 in studio), the rest guard behaviour that must stay. services/discovery/tests 1,315 passed (5 expected failures) and services/studio/tests 352 passed (this run did not hit the origin tests that lose their connection at random; #899 fixes their cause); docs, hygiene, plan, secret, lane and engine-import checks OK.
- NOT checked: a real AI call; web tests and a browser (no web file changed); the new Arabic lines, now with `vat_no`, by a native reader (ADR-0033).

## Review fixes, sixth round, 2026-12-24 (second read of the risky parts at d76d3e7e: security review not passed, one Medium; Opus 5.6)
- F1, Medium: the words such as "tax" or "licence", which switch on the stricter filter for split numbers, were looked up after the shared mask had run, and that mask can take the word out with an e-mail address or an IBAN. "mail tax@alnoor.com, number 3000.1234.5600.003" sent the number in full. `tell` now looks in the owner's text. The tests use the real mask, read at the provider client.
- The same trap elsewhere: one more place. A number before a currency is no amount when another number follows the currency; after the mask had taken that second number out, "5551234 SAR 0551234567" read as an amount and 5551234 was sent. The rule now counts a masked phone or number as a number. Not affected: a code sent alone, the VAT number, the injection check (all read the owner's text) and the question list (fixed text). Left: a number glued to a masked one by a currency, with no space, and up to four digits beside a masked number, both within the gaps that ADR-0139 names.
- F2: a code that letters split and that is sent alone is held back for letters of any alphabet ("1234-أب-56", "١٢٣٤/ق/٥٦"). At a number question such a code is refused with "I left out something", because a stored number takes Latin letters only.
- F3: "yes, not sure when" stored the usual setting: No on VAT registration, sandbox for "production, not sure". An answer beside "I don't know" now never takes the usual setting, with the AI on, down and off: the AI reads it, or the question is asked again. Wider than the report's function: any yes or no word counts at any length ("yes, no certificate yet, not sure when it comes"), and so do an option of a several-choice question and more than one number. "أي" after "لا أعرف" is "any" and no yes.
- Company names (item 33): "skip", "later", "تخطي", "لاحقا" and "مدري" count as whole words only, and a phrase only from the start of a word, both also after و or ف. "شركة التخطيط للتجارة", "Skipper Marine Trading" and "Slater Brothers" are taken; "ولا أعرف", "نتخطى" and "skipping" stay "I don't know" and are never stored as a name. A name that holds the whole word ("Later Living") is still not taken.
- ADR-0139, still Proposed: P1 has the looked-up words and the alphabets. P5 has the bare "100", "skip?", the answer beside "I don't know", and which questions are left open: the old sentence was not true while the AI works and finds nothing.
- What leaves for the provider, d76d3e7e against this change, with the real mask: 60,000 seeded messages through `tell`: 57,687 the same, 2,313 send less, none sends more. 6,000 through the chat: none sends more digits; 220 now go to the AI, all words that code used to take as "I don't know" (a company name, "yes, not sure when").
- RULES 42 self-review of the diff: no new route, secret or outside call; the filter only got stricter; the new patterns take at most 4 ms on 4,000 worst-case characters. It does not replace the review by a different model or founder.
- Seen, not changed: with the AI off, a question that is left open after three tries is left without a word, and "skip?" still takes the usual setting.
- Checks: 140 of the new cases failed on d76d3e7e first (85 in discovery, 55 in studio), the rest guard behaviour that must stay. services/discovery/tests 1,455 passed (5 expected failures). services/studio/tests 411 of 412: one origin test in test_apphost_decide.py lost its connection at random, as before (#899 fixes the cause); that file alone passed 3 of 4 runs, and one test failed in the fourth, whose name was not recorded. Docs, hygiene, plan, secret, lane and engine-import checks OK.
- NOT checked: a real AI call; web tests and a browser (no web file changed).

## Review fixes, seventh round, 2026-12-24 (re-check of 997e0e4a: RULES 42 PASS, F1 and F2 closed, F3 half open; Opus 5.6)
- The sixth round looked for known yes and no words beside "I don't know", and that list was too short: "registered, not sure when", "of course, later" and "مسجلين، لا أعرف الرقم" still stored No on VAT registration, and "ما عندنا، تخطي" stored Yes for a finance department. The rule is turned round: every word that is not a mere filler ("sorry", "yet", "please", "الآن", "والله") counts, so the message is read by the AI or asked again. A filler that the list misses only means one more question.
- The re-check's filler list, with two changes: more everyday fillers ("inshallah", "at the moment", "الحين", "دلوقتي", "آسف", "بصراحة"), and "one" only after "this" or "that", because "one, not sure" is a number.
- `_direct` no longer looks for numbers itself: a number is no filler.
- ADR-0139 P5 follows, and line 5 names the two P1 changes of the sixth round.
- Seen, not changed (Low of the re-check, accepted there): numbers glued to Arabic words with five digits or more in all ("10فروع 200موظف") are held back when sent alone, as "10branches 200staff" was before; with spaces they are sent.
- RULES 42 self-review of the diff: the filter is not touched; more messages reach it, because fewer count as "I don't know". It does not replace the review by a different model or founder.
- What leaves for the provider, against d76d3e7e: the 60,000 messages through `tell` as in the sixth round; 6,000 through the chat (more kinds of words than before): none sends more digits, 574 now go to the AI, all words that code used to take as "I don't know".
- Checks: 38 of the new cases failed on 997e0e4a first (16 in discovery, 22 in studio), the rest guard behaviour that must stay. services/discovery/tests 1,494 passed (5 expected failures), services/studio/tests 436 passed; docs, hygiene, plan, secret, lane and engine-import checks OK.
- NOT checked: a real AI call; web tests and a browser (no web file changed).

## Review fixes, eighth round, 2026-12-24 (final read of 54b4c1b8: RULES 42 PASS; the filler list, and older words; Opus 5.6)
- "I'm not sure", "I have no idea", "no idea at all", "لسه مش عارف" and "لا أعرف بعد" take the usual setting again; the seventh round had them asked once more. "I am, not sure" stays a yes beside a doubt.
- "sure, later" and "for sure, later" stored No on VAT registration. "sure" may be a yes, so it is no filler now, and both are asked again.
- Older code, the same on main, without `--ai`: "مش متأكد", "مو عارف", "لا أعلم", "no clue", "لا أذكر", "مش فاكر", "لا فكرة" and "no opinion" were stored as a No the owner had given, because a yes/no question takes a short message with a no word in it. They count as "I don't know" now, so the setting is marked as the usual one.
- A plain "I don't know" ends a question that was asked again, with the AI on, down and off, also when it is said twice; tested, so nobody is asked for ever.
- Seen, not changed: "I have no clue" and "not sure at all" are asked again, because "have" and "all" are no fillers. A message with more words that is sent twice is still asked again ("registered, not sure when"): taking the usual setting then would store the opposite.
- RULES 42 self-review of the diff: words only; the filter and what is masked are not touched. What leaves through `tell` is the same as at 54b4c1b8 for the 60,000 messages; through the chat none of 6,000 sends more digits. It does not replace the review by a different model or founder.
- Checks: 40 of the new cases failed on 54b4c1b8 first (19 in discovery, 21 in studio), the rest guard behaviour that must stay. services/discovery/tests 1,522 passed (5 expected failures), services/studio/tests 460 passed; docs, hygiene, plan, secret, lane and engine-import checks OK.
- NOT checked: a real AI call; web tests and a browser (no web file changed).

## Tokens or cost
Unknown. No provider spend.

## Next step
WEB-062: sign in to the provider, then measure how well real free-form messages are read, in both languages, and what one interview costs.
