# Session log: web-062-practice-ask-round11

Date: 2026-12-27
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Closes the High and the Medium of the read of round 10 and the partner's two Mediums. "Company invoices it has not paid" and «فواتير الشركة التي لم تدفعها» got what customers owe; "who did the company invoice that has not paid" got what we owe suppliers. One cause: "invoice" alone, also with "company" or "our", was taken for a customer's. That default is gone. A figure of one side comes only when the words say whose money it is.

## Files touched
- services/studio/practice/sides.py: "invoice" and "order" name no side. "It" that pays is the company. A noun between somebody and the verb takes the verb away from them ("do we have invoices not paid"). "Who did the company invoice" may have a verb or a noun, so it gets the buttons. «فواتير البيع» and "invoices from us" say their side by themselves now, the default did it before. The rule stands in three sentences in the module's docstring
- services/studio/tests/test_practice_ask_company.py: new, a grid of 4,264 questions and the sentences of both reads
- services/studio/tests/test_practice_ask.py, test_practice_ask_manners.py, test_practice_ask_sides.py, test_practice_ask_passive.py, test_practice_ask_unseen.py: expectations that gave a side to "invoice" or "order" alone. Most now say "customer invoices" or "sales order"; the questions of the unseen set are unchanged, only its count of figures is lower
- services/studio/README.md: what gets the three questions

## Decisions
- None that needs an ADR. Common questions that lose their figure and get the buttons of both sides: "unpaid invoices", "which invoices are overdue", "late invoices", "are our invoices overdue", "when are the invoices due", "unpaid orders", "what is our largest order", «الفواتير المتأخرة», «الفواتير غير المدفوعة», «متى تستحق الفواتير», «ما أكبر طلب لدينا». With "customer invoices", "sales order", «فواتير العملاء» or «طلب بيع» they have it.
- Two of these are labels of the buttons on the Ask page ("Which invoices are overdue?", "What is our largest order?"). Pressing the button gives the figure; typing the same words gives the buttons. The labels are in the pages' own PR.
- «فواتير الشركة التي لم تدفعها» gets the buttons and not what we owe, because it can also be read as "that were not paid".

## Checks
- A grid of 171,975 questions (company, our, my, the firm or nothing; invoice, bill, order; who paid or did not; relative clause, passive, pronoun, lateness; English and Arabic), by a script: wrong side 20,982 at f8d0ae957, 0 now; right figure 13,436, now 18,926; buttons 136,882, now 152,374; 675 a figure of neither side, before and now. An AI could pick a wrong side in none now. Four labels were corrected after the first run: a bill is a supplier's, "still to pay" is by us, "who paid" and "is anyone late on" our invoice is a customer.
- The older tables: 12,954 questions, 0 wrong, right 2,695, now 2,694. 11,565 questions, 0 wrong, right 2,673, now 2,671. The 184 unseen: 0 wrong, right 62, now 50.
- A second grid of 12,706 with sales and supplier invoices, written after the fix: it found "which company debts unpaid" and "how much are the company's debts unpaid" (customers' figure), fixed. Of its lines 18 still differ from their label, all of the kind "invoices to the company customers have not paid", which can be read as "the company's customers".
- Each new rule taken out once: a test turns red.
- `services/studio`, in two parts: 5,193 pass, 3 skipped. Five sentences were added to test_practice_ask_company.py after that; the file was run again and passes (79). `check_docs`, `check_repo_hygiene`, `check_plan_independence`: clean.

## Limits
- The grids are the author's own and the code was fitted to them. They are no proof for every sentence.
- "Our debts" and "our payments" are read as what we pay, "who is late" and "who has not paid" as customers.
- "Invoices it has not been paid for" gets the buttons and had the right figure before.
- Not checked: the Arabic by a native speaker, a real AI, the web pages.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: a read of f8d0ae957 to the new head by another model; the two button labels in the pages' PR.
