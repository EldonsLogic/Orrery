# Session log: web-062-amount-lows

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The low points that the partner-side read of #983 (at 0bc21671, RULES 42 PASS) left open for typed amounts, as a small PR on top of #983.

- **Too high:** ".5 million" was read as 5,000,000 and is 500,000 now, also ".5m" and «٫5 مليون». "A million take away a quarter" is 750,000. "A million riyals a year less a quarter" is asked again. "AED.5 million" can be read in two ways and is asked again.
- **A part of the amount:** "two dozen thousand" (24,000) and "fivehundred thousand" (500,000) are read whole. "A million plus 50 thousand", "a million + 50k", "a million or two", "the fiftieth thousand", "fifty thousnd" and "fivty five thousand" are asked again. Nothing misspelt is corrected.
- **A count behind the amount:** "above 50 thousand 2 managers approve", "over 50k 2 signatures", "20 thousand 15 per day" and «خمسين الف وعشر موظفين» are a limit of 50,000 (20,000) again. "One thousand five hundred per order" stays 1,500.
- **Typed as the answer:** when a typed answer about a limit holds an amount with a word and one number in digits, that number is not taken for the limit: "50k riyals but 2 managers can sign too" gave a limit of 2 and is asked again.
- **The time tests** compare the time for a text with the time for a quarter of it, in place of a limit in seconds. Today's code takes at most 4.8 times as long, the slow code before #983's fix 9.8 to 16.7 times; the limit is 8.

## Correction of an earlier sentence
The log and the PR text of #983 say that an AI figure waits for the owner's yes. That holds for a figure in a free message. A figure typed as the answer to the question just asked counts at once (`Interviewer.answer`, also when a model read it and is sure), and the owner sees it again on the plan page ("Where each line came from") and the approval page, and "Try your plan" shows it too. Both READMEs and the docstrings say so now.

## The read of fe155f5f by Claude Sonnet 5.6
RULES 42 PASS, 0 Blocker, High or Medium, 4 Low, all four taken here:
- **A second figure:** "above 50,000 need me, plus 20,000 for purchase orders" and "... need me and we deduct 500 from commission" give both figures again. A "for" right behind the second number makes two amounts. "Deduct" and "subtract" count only within two words of the amount.
- **A date or a unit:** "above 50 thousand until 31 December", "till 30 June", "or 100 units", «حتى 31 ديسمبر» and «او 100 قطعة» keep the limit. "A million or two" and "20 thousand to 30 may need me" are still asked again.
- **Where the owner sees a typed figure again:** corrected in the docstrings, both READMEs, this log and the PR text.
- **Ordinary words:** "bullion", "pillion", "fort" and «مليان» no longer make an amount unread.

A first version also read "we take off a quarter" as two figures; "Orders above 50,000 and we take away a quarter" would then have counted as 50,000. The comparison showed it before the push, and it is asked again. Still asked again, where 0bc21671 gave the limit: "above 50 thousand until 31/12" (only the 12 is read there, as on fe155f5f), "till 5 pm", and "above 50,000 and we deduct 500".

## The read of 048a27ce by Claude Sonnet 5.6
RULES 42 PASS, 0 Blocker, High or Medium, 4 further Low. Two are closed here, both of them read a figure that the owner did not say:
- **Words like "billion":** "2 bullion" and "2 مليان" counted as 2 at once. "Bullion", "pillion", "minion" and «مليان» directly behind a number are asked again, also in "above 50,000 bullion orders". Everywhere else they are ordinary words: "bullion 50 thousand, silver 20 thousand" gives both. "Fort" may be "forty" and is asked again beside a number.
- **"Deduct" as a second figure:** "a million riyals minus what we deduct 500" offered 1,000,000. "Deduct" and "subtract" make a second figure only when no other word for taking away, and no "what" or "which", stands between the two. The currency is not counted as a word, so "50,000 riyals and we deduct 500" is asked again like "50,000 and we deduct 500".

The other two stay: "above 50,000 plus 5,000 for the buffer" gives 50,000 and 5,000, never 55,000. "Fifty thousand until 31/12" leaves only the 12, and "5 thousand to 20 june approves" gives 5,000 and 20.

"Billing", "milling", "husband" and the Arabic adverbs «محليا», «ماليا», «ليكون» stay ordinary behind a number, as on 0bc21671: "above 50,000 billing department approves" and "50 ألف محليا" are 50,000.

## Files touched
- `services/discovery/interview/number_vocabulary.py`: new. The word tables (moved from `number_words.py`), the words beside a number, and the check for a misspelt number word.
- `services/discovery/interview/number_words.py`: a point in front, sums, "or two", words written together, a count behind the amount.
- `services/discovery/interview/extract.py`: a typed answer with a second amount; "-.5" is below zero.
- `services/discovery/interview/free_text.py`: a quote may begin with "$.".
- `services/discovery/interview/agent.py`, `services/studio/talk.py`, `services/discovery/README.md`, `services/studio/README.md`: when a figure counts.
- `services/discovery/tests/interview/`: `test_number_words_more.py` is new; the time tests in `test_number_words.py` and `test_number_marks.py`.

## Checks
- Tests first: the new test file has 188 cases. 109 fail on 0bc21671 and pass here, 78 pass on both because they must read as before, and one tests a function that is new.
- After the read of fe155f5f: 41 more cases (229 now), 22 of them fail on fe155f5f; the interview suite passes (1,992). 20 new conditions taken out one at a time, all noticed. 144,857 texts against 0bc21671 and fe155f5f: no figure that fe155f5f gave is lost, and the 177 limit answers that count at once now and were asked before are all the right 50,000. 8,000 random amounts with the new endings: no part.
- After the read of 048a27ce: 260 cases now, 21 of them fail on 048a27ce; the interview suite passes (2,023). 21 new conditions taken out one at a time, all noticed. 69,281 texts against 048a27ce: 7,196 differ and every one of them is asked again; none gives a figure that 048a27ce did not give. Against fe155f5f only a number directly in front of "minion" is lost.
- 100 rules taken out one at a time: every one is noticed (99 turn a test red, without one the reader never ends). Most of them ran on earlier commits of this branch, those that the last changes touch ran again on the final code. Two conditions that added nothing are gone.
- The table of the last rounds and more: old and new code on 45,301 texts (everyday sentences with amounts, all strings of the existing number tests, texts of this repo). 1,427 differ: the cases above, "50,000 plus 5,000" and "50 thousand or two" (asked now), commands such as "python3 -m", and "10 ب المية", which is a percent now and no limit. This table found two mistakes of this round before the push: the "m" of "I'm the owner" counted as an unread million, and a date beside a limit.
- 23,378 random amounts written out and then added to, written together, followed by a count or reduced: the whole amount or a question, never a part. On the old code 12,693 of them gave a part or the amount without the change.
- 4,027 random amounts with one letter wrong: 1,232 still leave a part (3,869 on the old code), see below.
- `services/discovery/tests/interview`: 1,951 passed here, one commit before the last. The chat host's tests and the full suites run on GitHub.

## Left as it is
- "One, two million" gives 1 and 2,000,000, as before.
- One wrong letter can still leave a part in two kinds of words: a misspelt short number in front («ثلاة وثلاثين ألف» gives 30,000) and a misspelt «ألف», which is too short to tell from other words («خمسين أنف» gives 50).
- "Twelve thousand and fifty employees" is read as 12,000 and 50 now, because the same wording states a limit and a count in "fifty thousand and ten employees".
- "Above 50 thousand fifteen managers approve" (in words, ten and more) is asked again, as before.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
A read by another model, then Eldon's line-by-line review. #983 goes first; this PR then moves to `main`.
