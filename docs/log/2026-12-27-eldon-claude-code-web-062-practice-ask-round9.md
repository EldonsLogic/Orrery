# Session log: web-062-practice-ask-round9

Date: 2026-12-27
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Closes the open Medium of #1036: "what have we been invoiced that is unpaid" asks what we owe and got what customers owe us. The whole class was tested, not this one sentence: who pays when something is invoiced, owed, paid or due "to us", "by us" or "from us", in both languages. Takes in main.

## Files touched
- services/studio/practice/sides.py: "invoiced" says who pays, like "sold": whoever is invoiced. "Invoice" and "bill" count as a verb behind "we" and before "us". «نحن دائنون» and "are we debtors" say who owes. Where the words allow both readings («دفعلنا», "unpaid invoices by us", "invoices unpaid from us", "unpaid invoices we got") no side's figure fits
- services/studio/practice/ask.py: a question about who invoiced whom reaches no AI; "how much money is left to be paid" is no question about the bank balance
- services/studio/tests/test_practice_ask_passive.py: new, 11,565 questions: every word in every form, with who pays beside each form
- services/studio/tests/test_practice_ask_sides.py, test_practice_ask_manners.py: one sentence each taken out, see Decisions
- services/studio/README.md: the forms, and which words stay unknown

## Decisions
- None that needs an ADR. Two questions lose their figure because they can be read both ways: "unpaid invoices by us" (invoices we wrote, or invoices we have not paid) and "any late invoices we got" (invoices we have, or invoices sent to us). "Have we got any late invoices" keeps its figure.
- "Billed" and "charged" stay unknown words, so they get the three questions.
- No line that a Sonnet model wrote in b56639632 or a5e691e1f was changed.

## Checks
- The 11,565 forms at 0192fe09b: 96 had a figure of the other side or of an open question, in 9 an AI could have picked one, and 9 had the bank balance. Now 0, 0 and 0. Right figures: 2,568 before, 2,673 now.
- The 12,954 questions of the last round: the same figures as before. 2,566 sentences of the tests: only the two above lost theirs. 4,344 with one letter wrong: no change. None newly reaches an AI.
- Rules taken out one at a time: each turns a test red; those that had none at first got a sentence.
- `services/studio` with main taken in: 5,125 tests pass. `check_docs`, `check_repo_hygiene`, `check_contracts`, `check_lanes`: clean.

## Limits
- Open from the review of 26 December: an AI's pick of the other side is still the first button, without a figure (Low 2); a figure added later without an entry in the table of sides would be shown, only a test catches that (Low 3).
- Not checked: the Arabic by a native speaker, a real AI, the web pages.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: a read of 0192fe09b to the new head by another model.
