# ADR-0174: E-invoicing in a Saudi plan waits for the company's VAT number

Status: Proposed
Owner: eldon
Approved by: pending, both founders (Tier 3, compliance)

## Context
The interview asks for the VAT number, and an owner may not have it at hand. Until WEB-062 (#1091), a Saudi plan of a company that is
registered for VAT switched e-invoicing on without the number. The validator refuses such a plan (`BP-EINV-002`, rule 13 in
[services/blueprint/README.md](../../services/blueprint/README.md)), so it could never be approved. In the walk through the online
demo this stopped a judge.

Saudi e-invoicing needs the number: the seller's VAT number is part of the QR code of each invoice
([cmp-070-storefront-pos-einvoicing-paths.md](../compliance/cmp-070-storefront-pos-einvoicing-paths.md), SA15).

## Decision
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

## Alternatives rejected
- Invent a number to fill the field: a made-up tax number could end up on an invoice, and nobody could tell it from a real one.
- Refuse the plan until the number is there: the owner can approve nothing, because of one number they may have to ask their accountant for.
- Switch e-invoicing on without the number: the validator's rule would have to go, and the plan would promise something that cannot work.

## What this does not decide
- The form of the number in each country (#1099).
- When a company has to register for VAT or start e-invoicing. That is the law's and the accountant's word (LEG-019).
- A company that is not registered, or not sure ([ADR-0146](ADR-0146-invoice-instead-of-tax-invoice-in-a-plan.md)).
- Real e-invoicing. The plan's setting is for the sandbox; no invoice goes to a tax authority yet (CMP-004, CMP-011).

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
- No approval is lost: a Saudi plan without the number could not be approved before.
- Tests hold each point, in `services/studio/tests/test_online_countries.py`, `test_apphost_vat.py` and
  `services/discovery/tests/test_template.py` (WEB-062).

## Supersedes
None.
