# Session log: web-062-practice-ask-round7

Date: 2026-12-26
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Fixes the second read of #1036 at cfa5f99cd (one Medium, three Lows; all four were right). The figure of who owes whom is never turned round.

## Files touched
- services/studio/practice/ask.py: `_parties`, `_turned` and the patterns `OWED_US`, `OWED_BY_US`, `WE_BUY`, `THEY_BUY`: a figure is taken back when the words give the other direction, for the whole company, one customer and one invoice; an AI may not pick it either. `HOW_MANY`: «كم» counts only before a bare singular («كم عميل»). `DUE_DAY`, `HOW_MUCH`: "due to date" asks for the amount. `LAST`: "Clientz" and "Vendora" are names. `BEHIND_THESE`: "which Snelling invoices" names Snelling
- services/studio/tests/test_practice_ask_direction.py: new, the table of who owes whom; test_practice_ask.py, test_practice_ask_documents.py: the sentences of the read
- services/studio/README.md: the direction, and which name close to a list word still passes

## Decisions
- None that needs an ADR. «ديون الموردين» and "debts of suppliers" are unclear and get the three questions; "supplier debts" and «مستحقات الموردين» stay what we owe.
- The same fault stood on the customers' side ("what are customers owed", "money owed to a customer", "which invoices have we not paid", "are we late with payments") and about one invoice ("how much do we owe on INV-0003"); it is closed with the same patterns, as is "how much did we buy from customers".
- No line that a Sonnet model wrote in b56639632 or a5e691e1f was changed.

## Checks
- The table, 1,168 sentences in two languages: 247 had a figure of the wrong direction before, none now. In the right direction 395 had their figure, now 409.
- 2,483 questions of the tests with one letter wrong: 1,340 had a figure, now 1,337 ("state of a purchaase order" and two like it get the three questions).
- 2,265 sentences of the tests: none lost its figure, none got another one. No sentence newly reaches an AI.
- 28 rules taken out once each: each turned a test red, but one that was not needed and is gone.
- Slowest new pattern on 4,000 characters: 2.7 ms (the slowest old one: 5 ms). Slowest `find`: 9.6 to 10.0 ms, before 9.3 to 9.4 ms.
- `services/studio`: 4,471 tests pass. The join with the online demo (746ebae5d) has no conflict; 3,263 tests of the practice company and the online answers pass there, and the table shows no wrong direction (275 before).
- `check_docs`, `check_repo_hygiene`, `check_contracts`, `check_lanes`: clean.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: a read of cfa5f99cd to the new head by another model, then the online demo takes this in.
