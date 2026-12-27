# Session log: web-062-practice-ask-round12

Date: 2026-12-27
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
The Ask page gives a figure of one side (what customers owe and buy, what we owe and buy) only for a fixed list of sentences. The rules that worked out from the words who pays whom are gone. Every other question about money, invoices, bills or orders gets buttons, with one of each side among them.

## Files touched
- services/studio/practice/sides.py: the lists, 103 forms in English and 68 in Arabic, 18 more about one customer of the records and 26 about one document, and the function that spells them out. The reading of who pays whom (`signs`, `fits`, `issued` and the class behind them) is deleted
- services/studio/practice/ask.py: `find` looks the whole question up in the lists first; that is the one way to such a figure. `_decide` still names the nearest question, which is then a button. An AI's pick of such a figure is a button. The words "with VAT", greetings and the name of the practice month are taken off before the look-up
- services/studio/tests/test_practice_ask_forms.py: new. One sentence or more for every form with its answer, every sentence the forms spell out, the sentences of the reviews, a word more or another word in every sentence, the AI
- services/studio/tests/test_practice_ask_documents.py: who pays a document
- services/studio/tests/test_practice_ask.py, test_practice_ask_manners.py: 162 wordings without a form moved to the new file, where the test wants their question among the three buttons
- services/studio/tests/test_practice_ask_sides.py, _passive.py, _company.py, _direction.py, _unseen.py: deleted with the rules they tested
- services/studio/README.md: what gets a figure

## Decisions
- None that needs an ADR. A question that no form has costs one tap. Common ones that now get buttons: "who hasn't paid", "who is late", "unpaid invoices", "sales of the company", "customer balance", a misspelt word ("custmers"), English and Arabic mixed in one question.
- "Purchase orders" and "overdue supplier bills" get buttons, as before: the practice month has no such answer.
- «مستحقات العملاء» has no form, because it can be read both ways. «ديون العملاء» has one.

## Checks
- The author's older tables, run once more by a script: 30,112 lines, 0 wrong-side figures. Right figures 6,943 at b62f199af, 324 now.
- The 455 questions of the last reader: 0 wrong; right 96 at b62f199af, 19 now.
- The 517 quoted texts of the reviews and result files: 20 have a figure, each on the right side by my own reading; 206 of the others are in the new test.
- Every sentence of the lists (22,450) was also read by a second, separate rule in the test: the sides agree. 12,000 random strings of the lists' words: no crash, and every figure on the side that rule reads.
- The 15 demo questions and the button labels of the pages: same answer and figure as at b62f199af, with everything approved.
- Six guards, each taken out once: a test turns red. One of them (a word written onto an Arabic name) had no test at first; it has one now.
- `services/studio`, in three parts: 5,007 pass, 3 skipped. Eight cases were added to test_practice_ask_forms.py after that; the file was run again and passes (578).
- `check_docs`, `check_repo_hygiene`, `check_plan_independence`, `scan_secrets`: clean.

## Limits
- The Arabic has not been read by a native speaker. A real AI and the web pages are not checked here.
- The web's fixture "chosen" (an AI picks the sales of the month) is not what this module gives any more; it has to be written again in the pages' pull request. A scratch copy of the demo join shows the same in four tests of test_online_answers.py, which is on the demo branch only: they let the AI pick `sales_month` and expect an answer.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: a read of b62f199af to the new head by another model; then the pages' pull request takes it in.
