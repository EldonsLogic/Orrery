# ADR-0146: When a plan says "Invoice" instead of "Tax invoice" and has no VAT report

Status: Accepted
Owner: eldon
Approved by: both founders on 2026-12-24. Eldon: "Yes, accept it", typed in the coordinator chat at 11:28:32Z, in answer to "Accept the rule: a plain "Invoice" for a company that says it isn't registered for VAT?"; the points of the rule and what is unchecked, Egypt first, stood beside the question. Partner (sayegh9): about 09:42Z, card 12, "12. A", on the condition that finding H1 is fixed; met at c8a94496 ([review](https://github.com/EldonsLogic/Orrery/pull/955#pullrequestreview-6494747856) and [comment](https://github.com/EldonsLogic/Orrery/pull/955#issuecomment-8029656204) of 10:24Z on #955). After c8a94496 point 1 was changed, to the careful side: a Yes taken from a VAT number also waits for the owner's yes at a later question. In point 3 only the text was corrected to match the code, which did not change there: a VAT question that was left unanswered does not come back. Both points name each case as the code has it. The merge of #955 is a separate word of Eldon. Tier 3, tax.

## Context
The one plan template names its sales document "Tax invoice" ("فاتورة ضريبية") and holds a VAT report. The interview asks
whether the company is registered for VAT. For a company that is not, both are wrong in the plan its owner approves.
Qatar is a market where we found no VAT: it is not on the tax authority's list of taxes, and the Qatar pack has it switched
off ([qatar-research.md](../compliance/qatar-research.md) Q1, [Q-202](../open-questions.md),
`components/compliance/country_pack/packs/qa/0.1.0/pack.json` `tax.vatSupported: false`).

## Decision
1. The plan says "Invoice" ("فاتورة") and leaves out the VAT report in two cases only:
   - the owner answered the VAT question with a clear No of their own, and it is confirmed. "We are not registered" is that answer at once at
     the VAT question, at the question for the VAT number (with the AI it waits for the owner's yes there, unless the chat took the Yes) and as
     the reply to the chat's own offer: when the chat takes a Yes from a VAT number, it says so and offers this reply (ADR-0139, P8). Only
     the next message is that reply. Beside a confirmed Yes it always waits for the owner's yes. At every other question:
     - beside a Yes, confirmed or taken from a VAT number, the change is listed and waits for the owner's yes, with the AI and without. Until
       then no VAT number is dropped and no plan says "Invoice". When the owner refuses the change, a confirmed Yes stays, and in place of a
       taken one the VAT question is asked;
     - after a confirmed No the chat says "Saved: not registered for VAT", and nothing changes;
     - after a No that was only the usual setting it brings the VAT question back (with the AI, its reading waits for the owner's yes);
     - at the question for the commercial registration it is about that registration, and the VAT answer stays;
   - the company is in a country where we found no VAT, whatever the owner answered. A Yes gets one sentence that says why, and
     the interview goes on. The list of these countries is `vat_applicable` in `COUNTRIES`
     (`services/discovery/templates/instantiate.py`), today Qatar. A test holds it equal to `tax.vatSupported` of the four
     country packs, so switching VAT on for a country is one value there and one in its pack.
2. "Not sure", no answer, the usual setting and an answer the owner has not confirmed keep "Tax invoice" and the VAT report in Saudi
   Arabia, the UAE and Egypt. Such a plan holds no VAT registration and no e-invoicing (`compliance.vat.registered: false`,
   `eInvoicing.mode: none`), as before this ADR. The chat and the plan page say all of this and tell the owner to check with their accountant.
3. Plain code decides this. The AI never does. Without the AI, a no counts as a clear No only when the words beside it leave it one
   ("no thanks", "no, not yet"). "No, registered", "no, we are", "لا، مسجلين" and "لا مانع" are asked again. With the AI its reading of
   them waits for the owner's yes. A message that nothing could read and that names VAT, tax, a TRN, ZATCA, «ضريبة», «القيمة المضافة» or a
   registration, and is no question, is about VAT, except at the questions for the commercial registration and the VAT number. After a No or a
   usual setting it brings the VAT question back, also after the last question. A confirmed Yes stays, and the chat says so. A VAT question
   that was left unanswered stays unanswered: the plan is then the one of point 2.
4. For Qatar the screens say "We found no VAT among the taxes of your country today" and that no accountant has checked it.
   They do not say that the country has no VAT ([marketing-country-facts.md](../research/marketing-country-facts.md) Q2; Q-406 c).
5. What stays for every company: the VAT number and VAT amount fields, the tax rules and functions, the VAT questions of the
   interview, "Tax invoices" in the app's Records menu and in the sample documents (they show the sample company), and the
   titles of printed documents, which come from the engine side. Only the question about the VAT number is left out, for a company with
   its own clear No and in a country where we found no VAT. It is asked once the No becomes a Yes.
6. When the country changes to one with VAT, the answer about the registration and the VAT number are asked again, because they were given
   for the old country. Until they are answered there is no plan to approve.

## What is UNVERIFIED about the law
The repo has no source that says what a seller without a VAT registration must, or must not, call its invoice. No accountant has checked
the law in any country yet. An accountant's word is needed before the first real customer (open question 1).
| Country | What the repo has | Open |
|---|---|---|
| Saudi Arabia | Registration is mandatory above SAR 375,000 a year (marketing-country-facts.md S3, an excerpt). A supply of non-registered sellers on a marketplace needs no tax invoice ([ksa-vat-return.md](../compliance/ksa-vat-return.md), "Sales without a tax invoice": our reading of one example) | Whether that holds for every unregistered seller, and what its document must show |
| UAE | Mandatory above AED 375,000 (marketing-country-facts.md U3). A tax invoice shows the supplier's tax registration number ([uae-tax-invoice.md](../compliance/uae-tax-invoice.md), Art. 59(1) b) | That a seller without the number may not use the name "Tax Invoice" is our inference |
| Egypt | Mandatory above EGP 500,000 (marketing-country-facts.md E3, an excerpt). The tax authority's page asks for electronic tax invoices "across all taxpayers" (same file, E5) | Whether an unregistered company must issue them too ([egypt-research.md](../compliance/egypt-research.md), question 1). If so, "Invoice" is wrong there |
| Qatar | No VAT on the tax authority's list (VERIFIED for that page). "No VAT in force and no date" rests on advisers (UNVERIFIED, qatar-research.md Q1) | An accountant's word, and the start date once a law exists |

## Open questions
1. An accountant for each market confirms the name for an unregistered seller, Egypt first (LEG-019 is the sign-off route).
2. Should a company without VAT also lose the VAT fields and the other VAT questions (prices with VAT, filing period, e-invoicing)? Recommended: later, as a reviewed change of its own.
3. When a country switches VAT on, plans made before that keep "Invoice" until their owner answers again. Who tells them?

## Alternatives rejected
- "Invoice" for "not sure" as well: a registered company could then approve a plan without its tax invoice.
- Asking again until the owner in Qatar says No: the interview never ends for an owner who says Yes.
- Naming the country in the texts: each new country would need new words in two languages.

## Consequences
- A plan with a confirmed No, and every plan in Qatar, has new content, so an approval given before has to be given again.
- Outside Qatar the plan of a registered company has the same document names and reports as before. For a trading company it is the same,
  byte for byte; for another kind of business `company.industry` names that kind (WEB-062).
- Before a real customer sees this: open question 1 (WEB-062, LEG-019).

## Supersedes
None.
