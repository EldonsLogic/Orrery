# Session log: web-062-practice-ask-round3

Date: 2026-12-25
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
The Medium of the partner's second read of the questions to the practice company (#1036, at aaeb673a1): "receivables from Best Buy" gave the receivables of the whole company, although the README promises no figure beside a name that no customer or supplier has. Now such a name is looked for in the places where these questions hold one, and the answer is "I can't match every word to a customer or a supplier of the practice company", without a figure and without asking an AI.

## Files touched
- services/studio/practice/ask.py: `NAME_PLACES` (after "from", "to", "by", "for" and the like, on either side of a word such as "balance", before "'s", and the Arabic forms), `CALLED_SO` (words of our own lists that a company may be called), `NO_NAME_HERE` (where those words are no name), `_is_plain`, `_behind_party` ("customer May"); an Arabic customer without "the" is found after «ل» too («لبقالة النافذة الزرقاء»)
- services/studio/tests/test_practice_ask.py: the nine texts of the review and 77 of our own in `STRANGERS`; `NO_NAME_IN_IT`, 216 questions that name nobody, the 20 of the page in both languages among them; the known customers and suppliers in the same places
- services/studio/README.md: what holds and which limits stay

## Decisions
- None that needs an ADR. In doubt the chat says that it can't match every word: "orders of Acme" gets that sentence now and got the three nearest questions before.
- A name beside a customer of the records counts too: "how much do Al Khaima and Best Buy owe us" showed what Al Khaima owes and shows no figure now.
- Limits that stay: "Total" right beside an amount is the total ("Total balance"); a name made only of words such as customer, order, stock or the practice month ("Order Bank", "October") is read as those words; other names made only of words the module has can still pass for them now and then ("Big Money: receivables", "what do we owe supplier Bill").

## Checks
- Of the 117 texts in `STRANGERS` 84 got something else before: 46 a figure by code, 20 a figure when an AI picked the question, the rest the three nearest questions.
- 3,703 questions that name nobody or a customer we have, English and Arabic, compared before and after: 2,707 had an answer and each has the same one.
- 11,320 sentences with 100 made-up names: before, 4,287 showed a figure of the company by code, or could by an AI's pick. Now 1,300 do; 43 of them fall under the last limit, the others under the first two.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: a second model reads this commit; the partner decides on #1036 and #1038.
