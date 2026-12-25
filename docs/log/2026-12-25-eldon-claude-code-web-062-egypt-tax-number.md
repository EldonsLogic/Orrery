# Session log: web-062-egypt-tax-number

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
A company in Egypt can give its VAT number of nine digits; the Blueprint contract, the template, the owner's corrections and the chat's question follow the company's country (Blueprint 0.16.0, ADR-0170 Proposed, Tier 3).

## Files touched
- `contracts/blueprint.schema.json`, `contracts/README.md`, `contracts/blueprint-modules.md`: version 0.16.0, the form of `company.vatNumber` by country
- `services/blueprint/validator/`: a finding never repeats a registration number; `BP-EINV-003`, a Saudi e-invoicing mode needs country SA
- `services/discovery/templates/`: number of digits per country in `VAT_NUMBER_DIGITS`, the question names the lengths
- `services/discovery/template_flow/`: the length for a correction comes from the draft's country
- tests: `contracts/tests/test_blueprint_vat_number.py`, `services/blueprint/tests/test_registration_numbers.py`, `services/discovery/tests/test_vat_number.py`, `services/discovery/template_flow/tests/test_tfl_vat_number.py`, and cases in `services/studio/tests/test_apphost_vat.py`

## Decisions
- ADR-0170 (Proposed). Sources for the four countries are in it, read on 2026-12-25: ZATCA, UAE Ministry of Finance, Egyptian Tax Authority, Qatar General Tax Authority.
- Not turned into a rule: the first and last digit 3 of a Saudi number (the country pack and the e-invoicing component check it), and the forms in Bahrain, Kuwait and Oman (UNVERIFIED, unchanged).

## Tokens or cost
Unknown.

## Next step
- Security review by a different model, Eldon's line-by-line review, the partner's review.
- Order: this change before #942 (BPL-047), which freezes the schema that every new draft names and then takes 0.17.0.
- Partner's lane, not changed: the Egyptian country pack still has a permissive `vatNumberPattern`, and the Saudi e-invoicing component repeats a refused VAT number in its message (`components/compliance/zatca_sa/phase1.py`).
