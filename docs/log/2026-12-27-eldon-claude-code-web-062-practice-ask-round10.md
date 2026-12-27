# Session log: web-062-practice-ask-round10

Date: 2026-12-27
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Closes the Medium and the Low of the read of round 9: "are the company invoices unpaid" got what we owe suppliers, "are the company invoices overdue" lost its figure. The cause was in the rule: behind "is the company" the noun "invoices" was taken for the verb "invoiced". The same rule also gave a customers' figure where the words name no side ("is anything unpaid").
Also closes two Mediums of the partner's read of df5d54560: A, "what is the unpaid amount we invoiced" was read as "we were invoiced"; B, "invoiced" misspelt behind "we have been" ("invoicd", "invoiceed", "invoicde") was read as our invoice.

## Files touched
- services/studio/practice/sides.py: whether "invoice" is the verb follows from its own form and its subject, no longer from "is" and "the company" standing near it. "Is" turns a verb round only when it asks about whoever does it ("are we invoiced"), not when it belongs to the amount. "Invoice" or "order" alone, also with "company", "business", "our" or "my", is ours to a customer. Words about debts and payments that name no side speak of both sides, so the buttons come
- services/studio/practice/ask.py: when the side is open, the nearest question of each side comes first
- services/studio/tests/test_practice_ask_unseen.py: new, 184 questions written before the fix, and, kept apart from them, the sentences of both reads
- services/studio/tests/test_practice_ask.py, test_practice_ask_manners.py, test_practice_ask_sides.py: expectations that gave a side to words without one, see Decisions

## Decisions
- None that needs an ADR. The partner suggests a figure only where "is" stands beside "we" or "we" has the plain verb, and buttons for every other sentence with "invoiced". Taken for "is" and "we". Not for "suppliers invoiced us" and "invoiced by us", which say who pays.
- "Company invoices" and "business invoices" have a clear side: the module reads "the company" as us and "invoice" alone as a sales invoice, so they are "our invoices".
- Lost on purpose, because nobody can tell whose money it is. A figure before, buttons now: "overdue", "past due", "total overdue", "money overdue", "how much money is overdue", "amount overdue", "is there anything overdue", "late payments", "when is the payment due", "is anything unpaid", «متأخرات», «مبالغ متأخرة». An AI could have picked a figure before, buttons now: "total outstanding", "what is owed", "balance owed", "when is our money due", "when is the total due". "Unpaid invoices" and "late invoices" keep their figure.

## Checks
- 184 questions written before the fix and not changed after it: wrong side 5 at df5d54560, 0 now; an AI could have picked a wrong side in 7, now in 1; right figures 60 of 145 with a clear side, 62 now.
- One of the 184 is expected to be open and may still get an AI's pick of what we owe: «ديون الشركة». The module reads it as «ديوننا», so the expectation is the doubtful part. It is named in the test and left as written.
- 1,328 questions put together from the frames of the partner's two Mediums, by a script: 117 of the wrong side at df5d54560, 0 now. A part of them are tests.
- Rules taken out one at a time: each turns a test red.
- `services/studio`: 5,128 tests pass. `check_docs`, `check_repo_hygiene`, `check_plan_independence`: clean.
- The 11,565 questions of round 9: 0 wrong, 2,673 right, before and now. The 12,954 of the round before: 0 wrong, 2,695 right, before and now.

## Limits
- Most clear questions of the new set still get buttons (83 of 145), and most of those did before.
- services/studio/README.md still says that "late payments" and "when is the payment due" are read as questions about customers. That file was outside this task.
- Not checked: the Arabic by a native speaker, a real AI, the web pages.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: a read of df5d54560 to the new head by another model, and the README sentence.
