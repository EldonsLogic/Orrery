# Session log: web-062-demo-follow-up-names

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The last small round on #1174: the three Lows of the read of a0e449dc0..1da031800, and two wording points of the demo.

- **One sentence for a number of another length behind its name (L-A).** "C.R.: 123456789" or "VAT: 123456789" hears how many digits can be stored, and no second sentence. Same with the AI, with the AI down and without one, and once the plan is made. A phone number or a year and a file number behind the name ("CR: 0501234567", "trn: 2026 12345") hears that the number should be sent on its own. Such a message is not sent to the AI any more.
- **A corrected country (L-B).** Egypt with a number that did not fit, then Saudi Arabia: "usual settings" keeps the company registered and asks for the number once more. `test_another_country_starts_anew` pinned the old outcome (not registered) and is replaced. After the owner's own "not registered" nothing is taken from that number, and the question comes again.
- **Arabic names (L-C).** «الرقم الضريبي», «رقم التسجيل الضريبي», «السجل التجاري», «رقم السجل التجاري» and «س.ت» are read like "VAT" and "CR": with and without colon and article, with final ى, with Arabic digits. The number must have the length of that country and waits for a yes. Fifteen digits behind «س.ت» or «سجل تجارى» were taken as a VAT number at that question; they are refused now, as behind "CR".
- **Arabic questions (4a).** The 22 lines of the trading template that spoke to several people speak to one, like the rest of the chat.
- **Approval page (4b).** "What is not covered" says why the VAT summary report is on the list, and the summary above names it.

## Files touched
- `services/discovery/interview/free_text.py` (`named_number`, the names), `agent.py` (`resolve_contradiction`)
- `services/studio/talk.py`, `apphost.py` (`_means_number`), `README.md`
- `services/discovery/templates/trading-distribution/questions.json` (22 Arabic lines)
- `web/app/src/components/approval/OwnerApprovalView.tsx`, `web/app/messages/en.json`, `ar.json`
- Tests: `services/studio/tests/test_apphost_number_names.py` (new), `test_apphost_vat_misfit.py`, `test_apphost_free_text.py` (one input), `test_apphost_vat.py` and `test_apphost_sector.py` (the new Arabic wording), `services/discovery/tests/test_template.py`, `web/app/src/components/approval/approvalPhone.test.tsx`

## Decisions
- None. No contract changed.

## Checks
- `services/studio/tests`: 7,477 tests in two halves, 7,476 passed. The red one, `test_a_short_registration_number_in_a_sentence_never_reaches_the_provider` with «س.ت 123456», expected a call to the AI that is no longer made; its input is a sentence now, and the file passes (350). 12 tests added after that pass.
- `services/discovery`: 3,852 passed, 5 expected failures. Three `evals/tests` files that read the questions: 67 passed.
- Web: 142 files with 4,139 tests, lint and typecheck green; the online demo's build with its own checks green (137 pages).
- Each of 22 new parts of the Python code and the questions, and both web lines, was taken out once: every time at least one test turned red.
- Replies and stored values before and after, 11,020 cases (name, number, country, question) for each of the three states of the AI: no reply has two sentences about one number (406 in each state before), nothing is stored without a yes, and no run of five digits reaches the AI.
- Browser on this machine with the stand-in AI (127.0.0.1), English and Arabic, light and dark, 1280 and 390 px: the chat paths above, the first questions and the approval page. Same words in all four sizes and themes of a language, no sideways scroll, no console error. With the AI down and without one: two combinations each. For the correction to Saudi Arabia the stand-in was given one more place name, outside the repository.

## Self-check for RULES 42 (by the author; it does not replace the review)
- More is stored than before only behind the Arabic names, and, once the plan is made, behind "VAT" for the number that is missing. It needs the exact length, the country's own, and the owner's yes.
- Less is stored: fifteen digits behind «س.ت» at the VAT question.
- Less is sent: a message that is only a name and a number goes nowhere.
- No tenancy, permission or approval rule changed.

## Limits
- A real AI, Docker and a phone were not tried. The Arabic was not read by a native speaker.
- "VAT number: 123456789" at Egypt's question is still asked for on its own, as before: the English names are the short ones. The Arabic full name is read.
- A number that did fit Egypt is dropped when the country is corrected to Saudi Arabia, and "usual settings" then makes a plan without a VAT registration; the chat says that it does not know. Older, not changed here.
- `docs/product/interview-protocol-v0.md` speaks to the owner in the plural in its Arabic questions, marked unreviewed. No other template exists yet.

## Tokens or cost
Unknown.

## Next step
WEB-062 stays open. #1174 needs a re-read of 1da031800 to the new head by a model other than Claude Opus 5.6, with the security review.
