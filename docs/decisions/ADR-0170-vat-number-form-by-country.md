# ADR-0170: The form of a company's VAT number follows its country

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3, `/contracts` and compliance: Eldon's line-by-line review, the partner's review, and a security review by a different model, RULES 42)

## Context
The Blueprint contract asked for 15 digits in `company.vatNumber` in every country. That is the form in Saudi Arabia and the UAE. A company in Egypt has a number of nine digits, so the product and the online demo refused it. Plan row WEB-062: a founder clicks through interview, draft and approval for each of the four markets.

What the authorities say, all read on 2026-12-25:

| Country | Form | Official source |
|---|---|---|
| Saudi Arabia | 15 digits, first and last digit 3 | ZATCA, E-invoicing Detailed Technical Guidelines, page 27: https://zatca.gov.sa/en/E-Invoicing/Introduction/Guidelines/Documents/E-invoicing-Detailed-Technical-Guideline.pdf |
| UAE | 15 digits (TRN) | Ministry of Finance, UAE Electronic Invoicing Guidelines, pages 7 and 55: https://mof.gov.ae/wp-content/uploads/2026/10/UAE-Electronic-Invoicing-Guidelines_En.pdf |
| Egypt | 9 digits, UNVERIFIED for today | Egyptian Tax Authority, how a company registers for e-invoicing, page dated 2021-12-19: the tax number of the company "المكون من تسعة أرقام" (made up of nine digits): https://portal.eta.gov.eg/en/node/148 |
| Qatar | no VAT, so no VAT number | General Tax Authority, Investors guide: "Qatar has not applied the Value Added Tax (VAT)": https://gta.gov.qa/en/investors-guide ; its list of taxes has no VAT: https://gta.gov.qa/en/taxes-info |

Limits of the Egyptian source: it is one page of the authority, five years old. The authority's developer pages set no length. One gives a nine-digit example (https://sdk.invoicing.eta.gov.eg/ereceiptapi/03-get-receipt-details/), another an example of eleven digits (https://sdk.invoicing.eta.gov.eg/documents/invoice-v1-0/). No official page says that the number may change its length, and no second official page that states nine digits was found.

**The Egyptian rule therefore stays UNVERIFIED, to be confirmed by the accountant (LEG-019).** The checklist of that row already has the accountant confirm a company's VAT registration in Egypt before live posting (EG-LP4); the form of the number belongs to that line.

## Decision
1. **Blueprint 0.16.0.** `company.vatNumber` has 15 digits in Saudi Arabia and the UAE, as before, 9 in Egypt, and is refused for Qatar. An unknown or missing country gets the 15-digit rule and is refused for the country itself, as before.
2. **Reserved countries stay as they were.** Bahrain, Kuwait and Oman keep the 15-digit rule. Their forms were not looked up: UNVERIFIED. An owner can still see and correct such a number.
3. **Saudi Arabia is not tightened here.** The contract still checks 15 digits only. The first and last digit 3 stay with the Saudi country pack and the e-invoicing component, which check them already.
4. **Nothing Saudi runs on an Egyptian number.** A `zatca` e-invoicing mode and the component `compliance.zatca_sa` need country SA (new rule `BP-EINV-003`), and a Saudi plan refuses nine digits.
5. **Every reader follows.** The template instantiator, the owner's corrections (`template_flow`) and the chat's question name the length of the country. Tests fail when one of their tables and the contract differ, and when a new place in the code has a length of its own. A number that is already stored is always shown; where the country has none, it cannot be corrected, only seen.
6. **The number stays out of findings.** The validator repeated the refused value in its message. For `company.vatNumber` and `company.crNumber` it now names the rule only.
7. **Who owns the form later.** The answer to Q-289 stands: the format checks move to the country pack that a plan names. Until that is built, the contract holds the form. The Egyptian pack still has a permissive pattern (`^[0-9A-Za-z/-]{1,64}$`), which is the partner's to narrow with the source above.

## Alternatives rejected
- Accept 9 or 15 digits in every country: a Saudi company could be approved with an Egyptian number.
- Accept any text for Egypt, as its country pack does: a typing mistake would reach the tax invoice.
- Do Q-289 now and read the pattern from the pack: the validator reads no pack today, and the pack that would answer for Egypt accepts almost anything.
- Leave Qatar at 15 digits: a plan could carry a number that no authority gave out.

## Consequences
- An Egyptian company can give its number and have its plan approved.
- A 0.15.0 plan of an Egyptian company with 15 digits, of a Qatari company with any number, or with a `zatca` mode or the Saudi e-invoicing component outside Saudi Arabia no longer validates. Our template makes none of these, and there is no live customer.
- If Qatar brings in VAT, or an authority changes a length, the contract changes with a new version and the source.
- **Order with ADR-0144 (#942).** That change freezes the schema which every new draft names (label 0.1.0). It has to freeze this one, so this change goes first and #942 takes 0.17.0. If #942 goes first, the frozen file would keep refusing Egyptian numbers in every new draft.
- **Order with #1091 (WEB-062, the demo's service).** It has its own table of 15 digits for every country. This change goes first, and #1091 then reads the length by country.
- An import from another system carries no country, so it still takes 15 digits only and leaves another number for a person to check (`services/discovery/blueprintmap`).

## Supersedes
none
