# Session log: web-062-practice-ask-round6

Date: 2026-12-26
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
Fixes the partner side's review of #1036 at d1ac86bb8 (Mediums M1 and M2, Lows L1 to L6) and two of the three Lows of our own read of that head. A name one letter from a word of the lists gets no figure of the company where a name may stand.

## Files touched
- services/studio/practice/ask.py: `_maybe_a_name`, `_sure` and `_surely` decide when a word that is only close to a list word is a misspelt one; used in `_is_plain`, `_behind_party`, `_unknown`, `_somebody` and `_one_record`. «يدين لنا» is "owes us" (`SHAPES`). `_not_asked`: how many there are, and who does not. "VAT on purchases", "VAT on sales" and "when is INV-0003 due" have their own figure. A tie for the largest order is said. A plan without due days says so
- services/studio/practice/manners.py: «بيدفع» is a verb about "him" too
- services/studio/README.md: the rule for names close to a list word, what a misspelt word costs, the question about "him" without a name
- services/studio/tests/test_practice_ask.py, test_practice_ask_documents.py: the review's sentences and more of each kind

## Decisions
- None that needs an ADR. A misspelt word where a name may stand ("unpaid invoises") gets the three questions now, its own among them. It keeps its figure when two letters changed places, when it says customer, supplier or approval with the right first letter, and where no name stands ("did we purchse", "which invoises").
- "When is INV-0003 due" had what is still open as its figure in a test; the figure is the day now, the amounts stand below it.
- L4 is closed for the answer only. `reminders.py` still gives the reason `none_late` for a plan without due days: a new reason needs a text of the reminders page (#1038).
- Left: L7 (as the README says), L8 (the check of an old merge), «سلام كم عليهم لنا» (would take the figure from «السلام عليكم كم عليهم لنا»).

## Checks
- The review's sentences on the old code: every one of M1 and M2 showed a figure.
- 9,690 made-up questions with a name one letter from a list word: 3,569 to 3,579 showed a figure, now 692. What is left: such a word typed alone, and words one letter from customer, supplier or approval.
- 1,984 questions of the tests with one letter wrong: 1,261 had their figure, now 1,056. The 205 others get the three questions. None got another figure.
- No sentence of these 12,000 newly reaches an AI. Slowest `find` of 180 long questions: 12.6 ms, before 12.3 to 13.2 ms.
- 27 rules taken out once each: 26 turned a test red; the last one (`_sure` in `_one_record`) has a test of its own now.
- `services/studio`: 4,196 tests pass, 3 skipped. The join with the online demo (746ebae5d) has no conflict; 2,991 tests of the practice company and the online answers pass there.
- `check_docs`, `check_repo_hygiene`, `check_contracts`, `check_lanes`: clean.

## Tokens or cost
Unknown. No AI call by the product.

## Next step
- WEB-062: a read of d1ac86bb8 to the new head by another model, then the online demo takes this in.
