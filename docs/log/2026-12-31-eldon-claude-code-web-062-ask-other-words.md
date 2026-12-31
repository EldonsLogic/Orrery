# Session log: web-062-ask-other-words

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The Ask page of the online demo understands questions typed in everyday words better, in English and Arabic (Gulf, Egyptian, standard). Eldon decided today to improve this first.

- **What the AI names is always the first button**, whichever of the 20 questions it is. Before, it was dropped when no word of the visitor was about it. It still becomes an answer only under the rules of #1036.
- **Everyday words, read by code.** Whole sentences with one meaning get their figure ("which product should I order again soon", «ما الذي يحتاج توقيعي»). Single words only bring one or two questions to the front of the buttons, so a wrong one costs a tap and never shows a figure. Where two questions fit, both come first.
- **Questions outside the list.** The text above the buttons says that the page answers a fixed set of questions about the practice company. The weather, a joke or a match hears that this is not about the company, and no AI is asked.

## Files touched
- `services/studio/practice/ask.py`, `sides.py`, `manners.py`: the words, the order of the buttons, the new sentence (en and ar)
- `services/studio/README.md`: how Ask reads everyday words
- `web/app/messages/en.json`, `ar.json`: `practiceAsk.unsureText`; `web/app/src/components/practice/Ask.test.tsx`
- Tests: `services/studio/tests/ask_other_words.py` (three sets of questions, new), `test_practice_ask_other_words.py` (new), `test_practice_ask.py`, `test_practice_ask_forms.py`, `test_online_answers.py`

## Numbers, before and after
Before is `main` at 4ae8a31a1. "Right" is the number of questions that one of the 20 answers; the others have no answer here. "With the AI" uses a stand-in that names the right question whenever it is asked. A wrong figure was shown 0 times, before and after, in every row.

| Set | Right / all | Answered at once | First button or answer, no AI | Among the buttons, no AI | First, with the AI |
|---|---|---|---|---|---|
| First: written before the words, which were chosen with it | 127 / 150 | 9 → 25 | 67 → 127 | 83 → 127 | 78 → 127 |
| Second: written after the words, unseen on its first run | 125 / 150 | 5 → 5 | 61 → 79 | 80 → 94 | 77 → 111 |
| Second, after words were added for it | 125 / 150 | 5 → 5 | 61 → 122 | 80 → 122 | 77 → 122 |
| Last: written when the words were finished, no word changed for it | 78 / 94 | 2 → 2 | 40 → 54 | 50 → 63 | 48 → 72 |

The last row is the honest one for questions nobody has seen: 51% → 69% first without the AI, 62% → 92% with an AI that picks right. The first two sets are now examples the words were made for. All three were written by the author.

How often the AI is asked: first set 85 → 68 of 150, second 92 → 92 of 150, last 58 → 58 of 94.

Old and new code on the same 35,369 sentences (the test sentences with a word added, taken out or swapped): 86 get a figure now, each read by the author and right; none lost its figure or shows another one; none goes to the AI that did not before, 258 no longer do. An earlier round of this comparison found that "who pays us" showed the overdue invoices; it now gets buttons, with a test.

## Decisions
- None. No contract, no rule of #1036 and no limit on the AI changed.
- One existing expectation changed: "tell me a joke" was in the list of unclear questions and now gets the sentence for questions outside the job.
- The amount held back for an AI call that failed stays as it is. A refusal that surely cost nothing already gives it back. For a timeout, a lost connection or a server error the provider's public pages (platform.claude.com/docs, errors and pricing, accessed 2026-12-31) do not say that the call is free, so giving it back could loosen the limit.

## Checks
- `services/studio/tests`: `test_practice_ask.py` 1,174 passed; the four other Ask files and `test_online_answers.py` 2,125 passed.
- Web: `Ask.test.tsx` 74 passed; the practice folder with the message, brand and online word tests 342 passed; lint of the changed test clean.
- `check_docs`, `check_repo_hygiene`, `scan_secrets`: see the pull request.
- The full suites run on GitHub at the pushed head.

## Limits
- Not run: a real AI, a browser, a demo build. The AI is a stand-in in every test.
- The new Arabic was not read by a native speaker.
- "Answered at once" hardly moves for unseen questions: a figure needs a whole sentence that is in the lists, on purpose. The gain is in the order of the buttons.

## Tokens or cost
Unknown. No paid AI call was made.

## Next step
WEB-062 stays open. The pull request needs a review by a model other than Claude Opus 5.6, with a set of questions of the reviewer's own.
