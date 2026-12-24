# Session log: web-062-sector-review-fixes

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The findings of the independent review of the kind of business and the VAT names are closed: the plan stays open for days, a company in Qatar gets through the interview and gets an "Invoice", and the pages say what really happens to a request.

## What changed
| Point | Before | Now |
|---|---|---|
| Component requests | One pipeline for all. It takes nothing over an hour after its last event, so the plan, the approval page and the decision failed with a 500 from then on | One request per company and need, filed once, each with a pipeline of its own; the id stays. At most as many as the needs in our list; gone with the runtime |
| The owner's own words | An invisible or right-to-left sign was shown as typed; a NUL was a 500 | Cleaned first, then addresses and long numbers are taken out |
| "10 بالمية", "في المئة", "بالمائة" | Asked again without the AI | Read as ten percent, at the discount question only |
| VAT in Qatar | "Yes" was asked again without end; "not sure" gave a "Tax invoice" | "Invoice" and no VAT report whatever is answered, one sentence that says why, and the interview goes on. The rule is the `vat_applicable` value of the country (`vat_applies`) |
| "Request CR-… is open. Our team decides how to build it." and "a person will look at it" | Nobody sees these requests in the demo | "Seshna has written request CR-9c9c67c6 for this part. In this demo nobody works on it." Every other sentence of this feature promises no person either |
| "hello", "go back", "Egypt" after "something else" | Kept as the kind of business | Asked again |
| "No, we are a factory" | Ignored without the AI once the question was past | Changes the answer at any question, and after the end |

## Results
- 60 made-up companies (4 countries; VAT yes, yes with a number, no, not sure, not answered; 3 kinds of business), plan content before and after. Saudi Arabia, the UAE and Egypt: the same, 45 of 45. Qatar: 15 of 15 finish with one plan per kind of business (6 never finished before, 6 had a "Tax invoice").
- Number answers without the AI, 5 questions, before the owner's-words change and now: the Arabic words for percent were the only plain answers lost. Still asked again on purpose: "3 branches this year", "50000 per month", "30 days from the end of the month", "50 ألف".
- Tests first: 61 of 265 failed on the unchanged code, and 7 of 42 in the web app. Now `services/studio/tests` and `services/discovery`: 2,915 passed, 5 expected failures; `evals/tests/test_e2e_rehearsal.py`: 23 passed (run on its own: in one process with the discovery tests two modules named `metrics` clash).
- 21 rules broken one at a time, each turns a test red ("no, we have a factory" only after its test was made sharper).
- Web: 111 passed (origins, plan, approval, messages); lint and typecheck clean.
- Looked at in the browser, English and Arabic, 375 and 1280 px: the plan and the approval page of a restaurant 30 hours after the first request, own words, and a company in Qatar with "Yes" and "I don't know". Nothing is wider than the screen, no console errors.

## Decisions
- [ADR-0146](../decisions/ADR-0146-invoice-instead-of-tax-invoice-in-a-plan.md) (Proposed, Tier 3): when a plan says "Invoice" instead of "Tax invoice".

## Files touched
- services/studio: `sector.py`, `apphost.py`, `origins.py`, labels, README, tests
- services/discovery: `interview/extract.py`, `interview/agent.py`, `templates/instantiate.py`, README, tests
- web/app: `components/origins`, `blueprint/origins.ts`, messages in English and Arabic
- docs/decisions: ADR-0146, INDEX

## Limits
- No accountant has checked the Qatar rule or the name of the document for a seller without a VAT registration in any of the four countries (ADR-0146).
- The Arabic lines have no native review (ADR-0033).
- "No, a dental clinic", "no, something else" and "actually we are registered" after the end still need the AI.
- Older lines of the chat and the plan page, from before this feature, still say that a person will go through some answers.
- No real AI call was made.

## Tokens or cost
Unknown. No provider spend.

## Next step
WEB-062: a second read of this round by another model, the merge into the demo branch, Eldon's and the partner's word on ADR-0146.
