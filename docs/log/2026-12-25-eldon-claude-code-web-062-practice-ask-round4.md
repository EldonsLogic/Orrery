# Session log: web-062-practice-ask-round4

Date: 2026-12-25
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Two Low points of our own second read of #1036 at ac33c22b5. Small words that name nobody ("please", "can you tell me", «لو سمحت», «هل لدينا») took the figure away: «هل لدينا فواتير متأخرة» got the sentence about an unknown name. "What do we owe suppliers in money" had lost its figure with the commit before. Both are fixed.

## Files touched
- services/studio/practice/manners.py: new, the greetings, requests and polite forms in both languages, and where such a word stays because it may be a name ("Right", «سلام», «رجاء»)
- services/studio/practice/ask.py: `find` reads the text without them (`_without_manners`, `_bare`); "there is", "we have" and "now" in Arabic name nobody; `MEASURE` ("in value", "in money", "ranked by value")
- services/studio/tests/test_practice_ask_manners.py: new
- services/studio/README.md: one sentence and its limit

## Decisions
- None that needs an ADR. An AI still reads the words as typed, after the mask.
- "By value" gets the buttons, as before the last commit: "Value" may be a name.

## Checks
- 636 questions with such words, 307 of them Arabic: 217 got their figure before, all do now.
- 117 stranger's names with each of these words before or behind them: 19,950 sentences, 12 show a figure. All 12 put "do we have" or the like before a whole sentence ("do we have Bill owes us").
- Of the 2,707 questions of the round before, each has the same answer; 27 more have one. The 11,320 sentences with made-up names: 1,297 show a figure, 1,300 before.
- 17 rules taken out once each: every one turns a test red.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: the partner's side reads aaeb673a1 to the new head. When #1076 takes this in, `test_online_answers.py:110` needs "or mail" for "or write to".
