# Session log: web-062-sector-and-vat

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The interview asks as its second question what kind of business it is, and the plan page and the approval page list what our one plan does not cover for that business. A company whose owner says that it is not registered for VAT gets an "Invoice" and no VAT report.

## What an owner gets
| Answer | Chat | Plan page and approval page |
|---|---|---|
| Trading | nothing new | nothing new |
| Shop, restaurant, services, factory | what the plan is built for | the parts it needs that we do not have, each with its component request; the parts of the plan it may not need |
| Something else | asks for the owner's own words, shows them without long numbers | the words, and that a person looks at it; no need is made up |
| Not answered | asks again, then goes on | that nobody told us, so we cannot say what is missing |
| VAT: No, in the owner's words | nothing new | "Invoice", no VAT report |
| VAT: not sure | the plan stays as it is until a person has checked | the line is for a person |

## Conversations and plans from before the question
A finished one stays finished, with the same plan, digest and approval; its page says that nobody told us the kind of business. A half-finished one gets the question next. A saved No to the VAT question gives a changed plan, so an approval of such a plan has to be given again.

## Results
- 45 made-up companies (4 countries, VAT yes, no, not sure and not answered, 3 sets of other answers), before and after: the 33 without a No to VAT have the same digest. The 12 with a No differ in the names of the invoice, the glossary term, the VAT report and its place on a home page.
- What would leave for the AI: one more entry in the list of questions and one more id in the reply schema. The instructions are the same.
- A need has no price: the quote lists it as a part we have no price for.

## Files touched
- services/discovery: `questions.json` (`q_sector`), `sector_needs.json` (new), `interview/extract.py`, `interview/apply_answers.py`, `gap_analysis/analyse.py`, READMEs, tests
- services/studio: `sector.py` (new), `apphost.py`, `origins.py`, `review.py`, `decide.py`, labels, README, tests
- web/app: `components/origins/NotCovered.tsx` (new), `blueprint/notCovered.ts` (new), both live screens, messages in English and Arabic
- docs/decisions/ADR-0139 (Proposed): the number of questions

## Decisions
- None.

## Limits
- The lists of needs are our first ones, not checked with owners. The Arabic lines have no native review (ADR-0033).
- The tax fields and tax rules of the plan are the same for a company without VAT: only names and the report change.
- No real AI call was made.

## Tokens or cost
Unknown. No provider spend.

## Next step
WEB-062: merge into the demo branch, a security and tax read by another model, one real run with the AI.
