# Session log: web-062-ask-other-words-fix

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The one fix round on #1234 after the read of af4731e4f (Claude Sonnet 5.6: security PASS, one Medium, three Lows, one note about `main`).

- **An item of the company was called off topic (Medium).** "How much stretch film do we have" heard that this is not about the practice company. "Film" is off the list, and so is every word with a second meaning in a business: figures that match, the capital of the business, the president, the news, «الدوري» (periodic), «مسلسل» (serial number), «مطر» (a man's name), «الأبراج», «حكاية». A test takes every name of the 21 test companies (items, customers, suppliers, cities, groups, units, price lists, warehouses, branches, departments, roles, the company), whole and word by word, in both languages.
- **Guards without a test (Low).** One each, red without the guard. One guard could never matter (a named customer already counts as a word about the company) and is gone.
- **The wrong pick in the tests could not become a figure (Low).** A new test lets the AI name each of the seven questions without a side, for all 394 questions. A figure of another question still comes for 8 of them, on `main` as here: "money" and "business", for which #1036 lets the AI pick any question, and a document's words. The test holds that list; it may only get shorter.
- **"What should we buy more of" (Low).** It may ask what runs low or what sells well, so it gets buttons: low stock first, best sellers second.
- **Three questions that a wrong pick answered, on `main` as well.** "What do our customers owe the bank", "how much money do we have left in the loan" and «كم المبيعات وكم رصيد البنك» get no figure now, whichever of the 20 the AI names. The code knows a loan, a fee, a debt to the bank, and the bank balance beside sales, stock, items or VAT; an Arabic "and how much" begins a second question, and both are offered.

## Found on the way
Without any AI, `main` shows the bank balance for "stock balance", "VAT balance", «كم رصيد المخزون» (the usual words for the stock on hand) and «كم المخزون وكم رصيد البنك». The same guard gives them buttons, the right one first.

## Correction to the first log
It says that a wrong figure was shown 0 times. That holds for the stand-ins used there: no AI, "none", the right question, and one question with a side. With a wrong pick without a side it is 8 of 394, the same before and after.

## Files touched
- `services/studio/practice/ask.py`, `sides.py`; `services/studio/README.md`; `services/studio/tests/test_practice_ask_other_words.py`

## Numbers, before (`main` at 4ae8a31a1) and after
| Set | Right / all | Answered at once | First, no AI | Among the buttons, no AI | First, AI picks right |
|---|---|---|---|---|---|
| First, words chosen with it | 127 / 150 | 9 → 24 | 67 → 127 | 83 → 127 | 78 → 127 |
| Second, after words were added for it | 125 / 150 | 5 → 5 | 61 → 122 | 80 → 122 | 77 → 122 |
| Last, never tuned for | 78 / 94 | 2 → 2 | 40 → 54 | 50 → 63 | 48 → 72 |

Only the 24 is new (25 before this round: "buy more of"). The AI is asked for 85 → 68, 92 → 92 and 58 → 58 questions, as in the first round.

Old and new code on 36,680 generated sentences: 85 gain a figure (each read, right), 125 lose one (two things in one, or the bank beside stock or VAT), none shows another one. These 125 now go to the AI, 267 others no longer do.

## Decisions
- None. No rule of #1036, no contract and no AI limit changed.

## Checks
- `services/studio/tests`: `test_practice_ask.py` 1,174 passed; the four sister files and `test_online_answers.py` 2,206 passed.
- Each new guard was taken out once, and at least one test turned red each time.
- No file of the chat and no web file changed in this round.

## Limits
- A wrong pick can still show a figure for the 8 questions above, and the bank balance for "how much cash did we spend". A guard there would also stop right answers ("do we have enough cash to buy or pay"), so it is left.
- Not run: a real AI, a browser, a demo build. The new Arabic was not read by a native speaker.

## Tokens or cost
Unknown. No paid AI call was made.

## Next step
WEB-062 stays open. #1234 needs a re-read from af4731e4f to the new head by a model other than Claude Opus 5.6.
