# Session log: web-062-ask-balance

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The second fix round on #1234, after the read of e05aa4643 (Claude Sonnet 5.6: security PASS, one High that `main` has too, two Lows).

- **"Balance due" showed the bank balance, by code alone (High, also on `main`).** The same for "unpaid balance", "bills balance", «الرصيد غير المدفوع», «مين عليه أكبر رصيد» and, found by putting every word the reader knows beside "balance" and «رصيد»: "who has a balance", «مين عليه رصيد», "the most balance", "approved balance", "balance limit". Code now shows the bank balance only beside six kinds of words (bank or cash, today, state, need, large, low). Any other word brings the choice of questions, also one that is added to the lists later. A test goes through every word.
- **No AI is asked about these.** Code answered them before, and an AI could only move a button, so the AI is not called more often.
- **The balance of a customer or supplier, under a wrong pick (Low, also on `main`).** "Customer balance", «رصيد الموردين», "balance to pay" and "how much cash did we spend" keep the buttons when the AI names the bank balance. With a word for the bank or the cash it may still answer ("bank and customers").
- **"What is the approval flow for large orders" (Low)** stays as it is: one tap.

## Files touched
- `services/studio/practice/ask.py`, `services/studio/README.md`
- Tests: `services/studio/tests/test_practice_ask_other_words.py`, `test_practice_ask.py`

## Decisions
- One old test changed: "balance of customers" wanted the bank balance when the AI names it. A visitor who types that asks what customers owe, so the choice of questions comes, with that one among the first two buttons.

## Measured, e05aa4643 against the new code
- The chat: 207 replies in nine replayed conversations (English and Arabic; without an AI, with a stand-in, with the AI down). No reply changed, so no first sentence either. AI calls of the chat 21 → 21.
- The Ask page, questions sent to the AI: the three sets 68 → 68, 92 → 92, 58 → 58; the reviewer's 167 questions 71 → 65; of 37,632 generated sentences none that was not sent before, 107 no longer.
- On those sentences 164 lose a figure, always the bank balance beside a word that asks for something else; none gains or changes one.
- The numbers of the sets (answered, first, among the buttons) are those of the first fix round.

## Checks
- `test_practice_ask.py`, its four sister files and `test_online_answers.py`: 3,507 passed.
- No file of the chat and no web file changed.

## Limits
- Not run: a real AI, a browser, a demo build. The new Arabic was not read by a native speaker.
- "Low balance" and "large balance" still show the bank balance.

## Tokens or cost
Unknown. No paid AI call was made.

## Next step
WEB-062 stays open. #1234 needs a re-read from e05aa4643 to the new head by a model other than Claude Opus 5.6.
