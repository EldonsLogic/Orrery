# Session log: web-062-taken-yes-waits

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The last small push of #955: a Yes to the VAT question that the chat took from a VAT number is replaced at a later question only after the owner's yes, and ADR-0146 says exactly what the code does.

## What changed
| Point | Before | Now |
|---|---|---|
| "We are not registered yet" at any question after the chat took a Yes from a VAT number | Saved at once: later the VAT number was asked again, and "I don't know" there dropped it; the plan had an "Invoice" and no VAT report | At once only as the very next message after the chat's offer, and at the question for the VAT number. At every other question it is listed and waits for a yes, with the AI, with the AI down and without it. Until then the VAT number stays and there is no plan with "Invoice" |
| The owner refuses that change | - | The VAT question is asked: nobody had answered it. A confirmed Yes stays, as before |
| The same words while another list waits | Saved at once | They go into the list when the AI reads them; with the AI down the list is shown again. One exception: as the reply to the chat's offer they count at once here too, with the AI on or down, and the other list goes on waiting. Without the AI only a yes or a no is read while a list waits, so the Yes stays |
| ADR-0146, points 1 and 3 | "At any question", "after a No or an open answer" | Each case by name: after a No or a usual setting the VAT question comes back; a question left unanswered stays so; the question for the commercial registration is left out; after a confirmed No the chat says "Saved" |

Main at 95609db37 is merged in, in a commit of its own. Only `docs/decisions/INDEX.md` met, and `scripts/merge_bookkeeping.py` resolved it.

### Joined with #957 (the plan and approval pages, main at 40fef55d)
- The merge commit 58bd3bcf resolves two files by hand: `LiveApproval.tsx` is main's, and `LiveBlueprint.tsx` keeps main's approved state of the plan and this branch's list of what is not covered. Every other file merged by itself.
- The commit after it gives `OwnerApprovalView.tsx` a place for that list, `beforePlan`: right after the summary and before the decision. An approved or closed plan shows it right after the summary, too. Without such a list (a trading company) the page is the one of #957, with the choice beside the summary.
- With the list, the choice stands below it at every width: beside the summary the approve button would come before the list from 1152 px on. The link to the decision at the top then shows at every width.
- The plan page has the list before the lines of the plan, and nothing is decided there.
- #957 shows no codes, so the parts that a kind of business needs stood in the price and in the plan's list of open parts as "Module", four times the same line for a restaurant (seen in the pictures). They have their names now, the words of `sector_needs.json` in both languages; a test holds the two equal.

### After the partner's rounds 3 and 4 (the last push)
| Point | What changed |
|---|---|
| L5: no test for the reply to the offer beside a list that waits | A new test in `test_apphost_vat.py`; the code is the same. The exception stands in the table above |
| L6: "to the careful side" in ADR-0146 | It holds for point 1. In point 3 only the text was corrected to match the code |
| M2: no test for a missing or broken list on the approval page | A new test in `notCovered.test.tsx`: the warning stands once, after the summary and before the approve button; the code is the same |
| L7: no test for the class `.stacked` | A new test there: set with the list, not set without it; the code is the same |
| An Arabic word with a vowel mark ("موظفًا.") did not end a sentence, so the words shown behind a fact ran on into the next sentences (found while the demo was written) | `_STOP` in `services/discovery/interview/free_text.py` counts a letter with its marks as one letter. A "no" or a "but" with marks in the next sentence is shown as well; one after an unmarked word was cut off before |

`_STOP` decides only what is shown around the quoted words. What is read and stored as an answer does not depend on it.

## Results
- Tests first: 33 cases were red on the unchanged code (27 of the 39 new ones about a taken Yes, and the six changed ones). The other 12 new ones hold what stays: the reply to the offer and the question for the VAT number.
- After: `test_apphost_vat.py` and `test_apphost_sector.py` 314 passed; `test_apphost_free_text.py`, `test_apphost.py`, `test_apphost_origins.py` and `test_apphost_decide.py` 461 passed, and the four cases that a first version of the changed test had wrong passed in a second run.
- Seven rules broken one at a time, each turned a test red, `not waiting and` before the kind of business included.
- Joined with #957: tests first (the place of the list: 3 red before the slot; the names: 2 red before the words). After: 432 passed in the 17 web test files of the plan, the approval, the messages and the demo; type check and lint clean. One test of #957 ("asks for a missing code in words that fit any phone") got `notCovered: null` in its fake host, as the real host always sends it; what it expects is the same.
- Looked at in the browser with the local host and made-up companies, in English and Arabic at 1280 and 375 px: a restaurant, a trading company and one whose kind of business nobody told us. The list stands above the decision, the headings follow each other, nothing is cut and the page does not scroll sideways. An approved plan was checked by a test only.
- Last push, L5: 6 cases; without `offered or` in `apphost.py` the four with the AI on or down are red. The test sets the waiting list by hand: in 60 random conversations (5,640 messages, 11 offers) the offer never stood beside an open list.
- Last push, M2 and L7: with a broken list hidden 2 cases are red; without `.stacked`, or with it always set, 1 case each. 256 passed in the 7 web test files of the approval and the list.
- Last push, the end of an Arabic sentence: tests first, 4 cases red (three sentences with marks, and the Arabic example of the demo, where all eight quotes tried ran over more than one sentence). After: `test_free_text.py` 706 passed, `test_apphost_origins.py` and `test_apphost_free_text.py` 380 passed. The English example is shown as before, and "ش.م.م.", "د." and "1.5" still end no sentence.
- The same rule before and after on the messages of `test_free_text.py`: the answers, the waiting changes and the flags are the same in all 301, and in all 326 when each Arabic letter gets a mark.
- Speed of that rule: at most 0.02 s on 100,000 characters. A first version, which could start a word after a mark, took 149 s; a test holds this and is red with that version.
- On the first merge commit alone `test_apphost_vat.py` (157) and `test_apphost_sector.py` (114) passed.

## Older test that changed
Six cases of `test_a_yes_taken_from_the_vat_number_is_said_and_can_be_taken_back` say yes to the change first, because other messages come between the offer and the words: the ones without "usual settings", in English and Arabic, with the AI, with the AI down and without it. The four with "usual settings" stay as they were: there the words are the next message after the offer.

## Files touched
- services/discovery: `free_text.py`, tests (`test_free_text.py`)
- services/studio: `apphost.py`, tests (`test_apphost_vat.py`, `test_apphost_sector.py`, `test_apphost_free_text.py`)
- web/app: `OwnerApprovalView.tsx`, `Approval.module.css`, `LiveApproval.tsx`, `LiveBlueprint.tsx`, `en.json`, `ar.json`, tests (`notCovered.test.tsx`, `live.test.tsx`)
- docs/decisions: ADR-0146, INDEX

## Decisions
- [ADR-0146](../decisions/ADR-0146-invoice-instead-of-tax-invoice-in-a-plan.md) is Accepted by both founders on 2026-12-24. The partner: about 09:42Z, "12. A", with a condition that was met at c8a94496; after that point 1 changed, to the careful side, and in point 3 only the text was corrected to match the code. Eldon: "Yes, accept it", typed in the coordinator chat at 11:28:32Z, after the first push of this session (6ac920bd), which had it as Proposed. An accountant's word is needed before the first real customer, Egypt first. The merge of #955 is a separate word of Eldon.

## Limits
- A word with other marks than the usual vowel marks (such as the small alef in "الرحمٰن") still ends no sentence: then more is shown.
- "Not registered" right after the offer counts at once, also when the e-invoicing question stands beside the offer.
- `agent.py:317-318` is left open: with a new country, a VAT answer equal to the old one is asked again, one question too many.
- No accountant has checked the law in any country yet. No new sentence for the owner, in either language; six names of parts are new in the web app's texts.
- The join with #957 was read by Claude Sonnet 5.6 on our side and by Claude Opus 5.5 on the partner's side (both at cccae514, no defect in the code). The last push after it was not read again on our side. No real AI call, no Docker; the full suites run on GitHub only.

## Tokens or cost
Unknown. No provider spend.

## Next step
WEB-062: the partner's short look at the new head, Eldon's line-by-line review and merge word, and the merge into the demo branch. LEG-019: an accountant's word on the name of the document, Egypt first.
