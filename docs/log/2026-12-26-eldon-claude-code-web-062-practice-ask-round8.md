# Session log: web-062-practice-ask-round8

Date: 2026-12-26
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
A question about one side of the money (what suppliers get, what customers owe) no longer gets the figure of the other side. This fault came back in three reviews, each time in other sentences. One check in one place now replaces the lists of patterns.

## Files touched
- services/studio/practice/sides.py: new. `SIDE` says of every figure whether it stands on the customers' side, the suppliers' side or neither. `signs` reads which sides a question speaks of, from its words and from who pays whom. `fits` lets a figure through only when the question speaks of no other side
- services/studio/practice/ask.py: `find` asks `sides` once, after a figure is picked; the same check limits what an AI may pick. Gone: `TOWARDS`, `TURNED`, `OWED_US`, `OWED_BY_US`, `WE_BUY`, `THEY_BUY`, `TO_US`, `BY_US`, `_PAPER`, `_debtor`, `_creditor`, `_parties`, `_turned` and the conditions about sides in `_decide`. New: `FORMS` («الموردان», «العميلان»), `CONTRACTED` ("we're" is "we are"), `CAPITAL` ("our Snelling" is a name), `_spelled`; "when is the amount due on INV-0003" gets the day
- services/studio/tests/test_practice_ask_sides.py: new. 12,954 questions put together from parts; the test works out the right side from the parts, not from the module. Beside it a table of plain sentences with those of the last three reviews
- services/studio/tests/test_practice_ask_direction.py: "which invoices have we not paid" moved from the three questions to what we owe
- services/studio/README.md: how the check works, and its limits

## Decisions
- None that needs an ADR. Where the side is open («ديون الموردين», "overdue debts") the visitor gets the three questions; when only one side was asked about, its questions come first.
- «كم عميل عليهم لنا» keeps the three questions: it asks how many customers, and no answer says that.
- No line that a Sonnet model wrote in b56639632 or a5e691e1f was changed.

## Checks
- The 12,954 questions at a458f59b9: 1,066 had a figure of the other side, and in 1,440 an AI could have picked one. Now 0 and 0. Right figures: 2,413 before, 2,695 now, none lost.
- 415 sentences written by hand, with the right side beside each: 59 wrong before, none now.
- 3,809 sentences of the tests: 38 got a figure, 5 lost one («ماذا اشترى», "what did he buy", had our purchases). None got another figure, none newly reaches an AI.
- 5,964 sentences with one letter wrong: 34 lost their figure, 12 got one. The 34 had a figure of the wrong side ("purchses from customers") or hold a name ("slaes Snelling"). None newly reaches an AI.
- 8,971 of the questions from parts with one letter wrong: one still gets a figure of the wrong side («كم لم يدفع من ديون لاموردين»), before 422 of 8,959.
- Rules taken out one at a time: each new rule of `ask.py` and each condition of `sides.py` turns a test red; those that had none got one, and one that was not needed is gone. Some single words in the lists `_NOUNS` and `_OWNED` have no test of their own.
- The join with the online demo (b047edf9e) has no conflict: 3,355 tests of the practice company and the online answers pass there, and 24 questions through the online app with an AI that always names the other side got no figure.
- Slowest `find` at 300 characters: 10.4 to 11.8 ms, before 10.4 to 10.6 ms. Slowest new pattern on 4,000 characters: 0.4 ms.
- `services/studio`: 4,729 tests pass. `check_docs`, `check_repo_hygiene`, `check_contracts`, `check_lanes`: clean.

## Limits
- The check knows the words of the module and the usual order of a sentence. It is no proof for every sentence.
- Not checked: the Arabic by a native speaker, a real AI, the web pages.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: a read of a458f59b9 to the new head by another model, then the online demo takes this in.
