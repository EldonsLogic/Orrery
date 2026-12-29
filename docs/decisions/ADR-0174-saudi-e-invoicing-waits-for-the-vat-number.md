# ADR-0174: E-invoicing in a Saudi plan waits for the VAT number, and a sample never covers a tax need

Status: Accepted
Owner: eldon
Approved by: both founders, points 1 and 2, as far as the words below name them (Tier 3, compliance). A yes to these points is no read of a
pull request and no approval of one.

> Eldon, 2026-12-26, about 23:13Z, asked "Do these ten points stand as recommended?", answered "Yes to all 10" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8106020849)). Row 1 of the
> table he was shown: "A Saudi company that's registered for VAT but doesn't have its VAT number at hand can still approve its plan." What it
> means: "E-invoicing stays off, and the company can't go live until the number is in." Row 2: "Sample parts never count as covering taxes or
> payroll." What it means: "The page then honestly says "Not covered yet"."

> The partner, 2026-12-28, 19:12Z, typed in chat: "A as recommended for all the opened cards" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8161380391)). What A was on the card "ADR-0174,
> points 1 and 2": "A Saudi company registered for VAT, without its number at hand, can approve its plan. E-invoicing stays off and it cannot go
> live until the number is in. Sample parts never count as covering tax or payroll".

## Context
The interview asks for the VAT number, and an owner may not have it at hand. Until WEB-062 (#1091), a Saudi plan of a company that is
registered for VAT switched e-invoicing on without the number. The validator refuses such a plan (`BP-EINV-002`, rule 13 in
[services/blueprint/README.md](../../services/blueprint/README.md)), so it could never be approved. In the walk through the online
demo this stopped a judge.

Saudi e-invoicing needs the number: the seller's VAT number is part of the QR code of each invoice
([cmp-070-storefront-pos-einvoicing-paths.md](../compliance/cmp-070-storefront-pos-einvoicing-paths.md), SA15).

Once the number is in, the plan sets e-invoicing. Until now the approval page then counted it as covered, because the library of the demo
holds a test file with its name (`services/blueprint/fixtures/registry/compliance.zatca_sa.json`: "It describes no real component and
ships no code"). A plan for the UAE said "Not covered yet", and the accountant's view of the same Saudi plan said that Seshna sends no
invoice to a tax authority.

## Decision
### Point 1: e-invoicing waits for the number
For a company in Saudi Arabia that is registered for VAT and has given no VAT number:
1. **E-invoicing is off in the plan** (`eInvoicing.mode: none`, no ZATCA component). The VAT registration and the VAT settings stay
   (`number_first` and `e_invoicing` in `services/discovery/templates/instantiate.py`).
2. **The plan can be approved.** The chat asks for the number before it makes the plan and takes "I don't have it at hand" as an answer.
3. **The plan cannot go live.** The open row `vat.number` blocks production (`services/discovery/gap_analysis/analyse.py`). A registered
   company in any country gets this row.
4. **Everyone who reads the plan is told.** The chat, the approval page, the plan page and the accountant's view of the plan say that
   e-invoicing is off until the plan has the VAT number.
5. **The number switches it on, in the sandbox.** The owner writes it in the chat and says yes. That makes a changed plan, which needs its own approval.

The validator's rule and the contracts stay as they are.

### Point 2: a sample never covers a tax need
A part that is only a sample or a test file does not count for a tax need, in any country: e-invoicing, VAT, the VAT report, payroll and
wage protection (`coverage` in `services/studio/review.py`, which gives the gap analysis our own parts as its `tax_library`). A part of
our own does not count either while a part that it needs is only a sample. So:
- Saudi e-invoicing is "Not covered yet", in the sentence the UAE and Egypt have, on the approval page and on the plan page. The
  accountant's view says the same about today.
- The VAT report is "Not covered yet" in every plan that holds it: it needs the sales invoice and the purchase invoice, and the library has
  only samples of both. The planned price stays the same.
- The page leaves the module behind such an open line out of the number of covered items (`web/app/src/approval/gapLines.ts`).
- The plan can still be approved. It cannot go live, as before.

## Alternatives rejected
- Invent a number to fill the field: a made-up tax number could end up on an invoice, and nobody could tell it from a real one.
- Refuse the plan until the number is there: the owner can approve nothing, because of one number they may have to ask their accountant for.
- Switch e-invoicing on without the number: the validator's rule would have to go, and the plan would promise something that cannot work.
- Leave the word "sample" beside the part and count it as covered: the page then lists what is missing before going live, and e-invoicing is
  not on that list.
- Take the real Saudi part (`components/compliance/zatca_sa`) instead of the test file: it does phase 1 only, and the plan sets phase 2.

## What this does not decide
- The form of the number in each country (#1099).
- When a company has to register for VAT or start e-invoicing. That is the law's and the accountant's word (LEG-019).
- A company that is not registered, or not sure ([ADR-0146](ADR-0146-invoice-instead-of-tax-invoice-in-a-plan.md)).
- Real e-invoicing. The plan's setting is for the sandbox; no invoice goes to a tax authority yet (CMP-004, CMP-011).
- The other samples. Invoices, credit notes, payments and stock are samples too, and still count as covered; the page says that the list of
  covered items is an example. Without a `tax_library` the gap analysis (`services/discovery/gap_analysis`) judges the one library it is
  given, as before.
- Withholding tax. The gap analysis has no line for it, so no page says that it is covered or missing.

## Open question
**Do the UAE and Egypt wait for the number too?** Today a registered company there keeps e-invoicing on in the sandbox without one
(`test_elsewhere_a_missing_vat_number_leaves_the_e_invoicing_of_the_plan` in `services/discovery/tests/test_template.py`), and only
going live is closed. Recommended: yes, for one rule in every country with e-invoicing. A UAE tax invoice needs the seller's tax number too
([uae-tax-invoice.md](../compliance/uae-tax-invoice.md), Art. 59(1) b), and in Egypt the issuer of an e-receipt is known by it
([cmp-050-pos-vendors-egypt-qatar.md](../research/cmp-050-pos-vendors-egypt-qatar.md), E4). It is built in a later change, only after both
founders have said yes.

## Consequences
- An owner without the number at hand gets a plan, can approve it, and can try the practice company.
- An owner may overlook that e-invoicing is off. Point 3 then holds: the plan does not go live.
- No approval is lost: a Saudi plan without the number could not be approved before, and an approval that was given stays, because it is
  bound to the plan and the price. Its page then shows the longer list.
- When a real part for a tax need is in the library, it counts, and the words on the plan page and in the accountant's view change with it.
- Tests hold each point, in `services/studio/tests/test_online_countries.py`, `test_apphost_vat.py`, `test_studio_gaps.py` and
  `services/discovery/tests/test_template.py` (WEB-062).

## Supersedes
None.
