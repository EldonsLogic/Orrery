# Session log: web-062-yes-before-a-change

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The findings of the partner's first review of #955 and the open points of our own read are closed: a confirmed answer of the owner is replaced only after the owner's yes, with the AI and without it, and the approval page no longer says that all is covered for a business we have no list for.

## What changed
| Point | Before | Now |
|---|---|---|
| H1: "we are not registered yet" at a later question, without the AI | A confirmed Yes to VAT became No at once: "Invoice", no VAT report | The change is listed and waits for a yes. Until then the plan stays as it was. With no confirmed Yes, these words at another question bring the VAT question back |
| Same pattern: "No, we are a factory" at any question | A confirmed kind of business was replaced at once, also with the AI | Waits for a yes. With nothing confirmed it counts at once, as before |
| Same pattern: words about VAT that nothing could read | They took a confirmed Yes away and asked again | The Yes stays, and the chat says "I kept your earlier answer" |
| A waiting list without the AI | There was none | Only yes or no is read; anything else shows the list again |
| M1: "something else", or nobody told us the kind of business | No row on the approval page was about the business; with all other rows covered it would have said "Everything in your plan is covered." | One open row: "A person has to look at what your kind of business needs". It blocks production, and no component request is made up |
| L1: two readings of the plan at once | Two requests for one need were possible | A lock around looking for a request and filing it |
| L2: the library covers every need | A panel over an empty list | No panel |
| L3: "not sure" about VAT | The text named what the plan keeps | It also says that the plan has no VAT registration and no e-invoicing, in the chat, on the plan page and in ADR-0146 |
| "no extra VAT", "no, plus VAT", "no separate tax" | Stored as No | Asked again |
| "no longer registered", "we deregistered", «ألغينا التسجيل» at the VAT number | "I could not read the answer" | Read as "not registered" |
| "we were not registered" | A No | Asked again: it is about another time |
| ZATCA, «القيمة المضافة» after a No, without the AI | "Invoice" stayed and nothing was asked | The VAT question comes back |
| A reply that is held back after the last question | "I'll ask again", and nothing was asked | "Send me any message and we'll go on." |

Looked at and left: the country changes only through the list, with a yes; the limits and all other answers are stored only at their own question, or wait for a yes. An answer that the plan cannot be built with (a VAT number beside a No, a name that is too long) is asked again with the reason, as ADR-0139 says. "Not registered" still counts at once where the chat took a Yes from a VAT number and offered this reply (ADR-0139, P8): that Yes was never the owner's.

Main at 81428130 is merged in, and then main at 7d779eed (#938, #941: none of our files). In the first merge two places met: `docs/decisions/INDEX.md` (by script) and one place in `services/studio/apphost.py`, resolved by hand: the line about answers that need a person keeps main's reason why a price list stays, and leaves out the kind of business, which has its own sentence.

## Results
- Tests first: 103 of 623 in the five touched test files were red on the unchanged code (one of them because main now asks for a longer key in a test). The new lines about "not sure" were tried against the old texts and were red too.
- After: the studio host (chat, decisions, sources), the interview and the owner approval: 2,168 passed; the gap report: 180; the practice company and its month (#928, #945), the reports and the store: 341; `evals/tests/test_e2e_rehearsal.py` with the interview: 1,223. The full suites run on GitHub.
- 19 rules broken one at a time, each turned a test red.
- 66 made-up plans (4 countries; VAT yes, no, not sure; 6 kinds of business) go through the practice company of #928: every check passes, and the figures of the month are the same for every kind of business.

## Older tests that changed
- Four tests now say yes to the change: `test_not_registered_in_place_of_the_number…[yes]`, `test_the_kind_of_business_is_corrected_in_the_owners_words`, `test_a_finished_plan_follows_the_corrected_kind_of_business` and `test_other_words_after_the_last_question…[no, we are a factory]`.
- `test_no_price_lists_with_quotes…` from main answers the new second question.

## Files touched
- services/studio: `apphost.py`, `talk.py`, `sector.py`, `decide.py`, `review.py`, labels, README, tests
- services/discovery: `gap_analysis/analyse.py`, `owner_approval/sections.py`, `interview/extract.py`, labels, README, tests
- web/app/messages: two sentences in each language
- docs/decisions: ADR-0146 (points 1 to 3), INDEX

## Decisions
- [ADR-0146](../decisions/ADR-0146-invoice-instead-of-tax-invoice-in-a-plan.md) (still Proposed): points 1 to 3 say what is above.

## Limits
- A conversation from before the question about the kind of business has the same plan, and one open row more on the approval page.
- With a new country, a VAT answer that equals the old one is asked again: one question too many (`agent.py`), not a one-line repair.
- New Arabic without a native review (ADR-0033): the row about the kind of business, its reason in the gap report, the two sentences for "not sure", and the end of `not_shown`.
- No other model has read this round yet. No real AI call was made. No Docker. The web tests run on GitHub only.

## Tokens or cost
Unknown. No provider spend.

## Next step
WEB-062: the partner's second look at the changed places, the merge into the demo branch, both founders' word on ADR-0146, and the partner's word on what changed in ADR-0139 after 0708d729.
