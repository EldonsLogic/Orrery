# ADR-0125: UAE full tax invoice layout (CMP-046 slice 1): contents, refusals and neutral print

Status: Accepted
Owner: partner
Approved by: Eldon and partner (Eldon 2026-12-17, PR #759 comment 7814151807; partner 2026-12-17, PR #759 comment 7821342572)

## Context
- PR #759 (CMP-046 slice 1) adds the branded UAE full tax invoice layout, locked as `tax_invoice_ae` (`apps/engine/change_engine/change_engine/print_formats/uae_tax_invoice.py`). It also changes when the neutral print refuses a UAE invoice.
- RULES 42 asks for an ADR when code touches compliance. The round-1 security review of #759 found that no accepted ADR covers the UAE invoice contents or refusals. The accepted ADRs cover only parts:
  - ADR-0014: the legal layout wins over branding.
  - ADR-0015: document templates belong to country packs.
  - ADR-0031: who may write tax code, and that the engine is the one authority for amounts.
  - ADR-0033: rounding and Arabic review.
  - ADR-0104: the UAE stays out of the sold scope until its release passes.
  Q-553 is an answered open question, not an ADR.
- **Source text.** Cabinet Decision No. 52 of 2017 (VAT Executive Regulation) Art. 59, as amended, in the Ministry of Finance consolidated text. Both files were accessed 2026-12-16. URLs, pages and SHA-256 hashes are in `docs/compliance/uae-tax-invoice.md`:
  - English, marked "not an official translation": https://mof.gov.ae/wp-content/uploads/2026/10/Cabinet-Decision-No.-52-of-2017-of-the-Executive-Regulation-of-Federal-Decree-Law-No-8-of-2017-and-its-amendments_En.pdf
  - Arabic, the binding text: https://mof.gov.ae/wp-content/uploads/2026/10/Cabinet-Decision-No.-52-of-2017-of-the-Executive-Regulation-of-Federal-Decree-Law-No-8-of-2017-and-its-amendments_Ar.pdf
  - The round-1 reviewer fetched both independently, matched the hashes and confirmed the item list (a) to (l). The consolidation runs to Cabinet Decision 149/2026, which leaves Art. 59 alone. The effective date of 149/2026 was not checked (UNVERIFIED).

## Decision
1. **Contents (Art. 59(1)).** The layout prints the full tax invoice:
   - (a) "Tax Invoice" / "فاتورة ضريبية";
   - (b) supplier name, address and TRN;
   - (c) recipient name and address, and the recipient's TRN when registered;
   - (d) invoice number; (e) issue date; (f) supply date when it differs;
   - (g) line description; (h) unit price, quantity, rate and amount;
   - (i) discounts; (j) gross amount and (k) tax, all in AED.
   Art. 59(4) makes the full tax invoice valid wherever a tax invoice is required.
2. **Reading of (c).** The Arabic reads "اسم وعنوان المتلقي أو المستلم ورقم التسجيل الضريبي الخاص به في حال كان مسجلاً". "If registered" governs only the TRN, so the recipient's name and address are required on every full tax invoice. This is the stricter reading; a UAE tax lawyer is needed only to relax it. The caller must state `buyer.vat_registered` as a real true or false: true requires the TRN and false refuses one. Any other value, including `1`, `1.0`, `0` or `"yes"`, is refused.
3. **Reading of (h): open.** Neither text says whether the per-line "amount payable" includes VAT. The wording leans towards including it: (h) uses "المبلغ المستحق دفعه", and (j) uses "المبلغ الإجمالي المستحق دفعه" for the overall total. The column keeps its current label ("Amount") and prints the engine's line amount before VAT. No tenant uses this layout until a UAE tax lawyer answers (RULES 33).
4. **Amounts (ADR-0031).** Every printed number is the engine's. The layout only compares and refuses; it never corrects:
   - the tax-invoice amount check, at 2 decimals;
   - taxable + VAT = grand total;
   - each line rate is a fraction from 0 to 1;
   - the engine's total VAT equals the sum of line amount x rate within one minor unit (one fils, the rule the amount check already applies to engine-rounded figures);
   - when the lines at their rates carry no VAT (for example a zero-rated-only invoice), the engine's total VAT must be exactly zero: there is no rounding to allow for;
   - a document discount the engine did not spread onto lines with different rates is refused.
   Line categories are limited to `S` (rate above 0) and `Z` (rate 0).
5. **Refused, each with a stable code, until a later slice builds it:**

   | Case | Code |
   |---|---|
   | Simplified tax invoice (Art. 59(2), (5), (16)) | `uae_simplified_tax_invoice_unsupported` |
   | Any currency but AED | `uae_tax_invoice_currency_unsupported` |
   | Reverse charge (Art. 59(1)(l)) | `uae_reverse_charge_unsupported` |
   | Invoices raised by the buyer (Art. 59(9)) | `uae_buyer_raised_invoice_unsupported` |
   | Agent invoices (Art. 59(11)) | `uae_agent_invoice_unsupported` |
   | Implementing State supplies (Art. 59(12)) | `uae_implementing_state_supply_unsupported` |
   | Tax credit and debit notes (Art. 60) | `uae_tax_note_unsupported` |
   | A supplier outside the UAE | `uae_tax_invoice_supplier_not_in_uae` |

   Nothing is assumed: the caller states each case flag as `false` and states the supply date. Only a real `true` counts as the case itself; any other value (`1`, `"yes"`, a blank) is refused as not stated, so the adapter must send real booleans. The layout also refuses, without a stable code:
   - other VAT categories and exemption reasons;
   - notes, terms and references to an earlier invoice;
   - a TRN that does not fully match the AE pack's `tax.vatNumberPattern`, which the caller passes. That pattern is UNVERIFIED in the pack's evidence.

   The new Arabic labels are unreviewed (ADR-0033), so the layout is refused outside dev and test.
6. **Where the layout sits.** The layout lives in the engine app's `print_formats`, next to the Saudi, neutral, quote and purchase-order layouts that share its locked-layout verifier, amount check and branding. The AE country pack (ADR-0015) keeps `printFormats.templates[0].templateRef: pending:ae_tax_invoice_mode`. The pack names a template; it does not hold renderer code. The reference changes from `pending:` to this layout only in a later change, when all of these hold:
   - a router sends UAE companies to the layout;
   - the Arabic labels are reviewed;
   - the lawyer has answered (h);
   - `AE-release` passes (ADR-0104).
   Pointing the pack at the layout earlier would advertise a template no tenant may use.
7. **Neutral print and AED from a supplier outside the UAE (round-1 finding M4).**
   - ERP-007's own neutral print refuses a UAE supplier (`uae_tax_invoice_mode_unavailable`). UAE country spellings are normalised before the check: case, dots, brackets and invisible Unicode format characters (such as a right-to-left mark) are ignored. A value also names the UAE when it contains `UAE`, `EMIRATES`, the Arabic "امارات" or "إمارات", or an emirate's name as a whole word (Eldon's line-by-line of #759, item 6): for example `UAE - Dubai`, `Dubai, UAE`, `United Arab Emirates (UAE)`, `Abu Dhabi`. `Saudi Arabia`, `Arab Republic of Egypt` and `دولة قطر` do not match. It also refuses an AED invoice whose supplier has no country. On the engine, the installed print also refuses a Company with no country, with the message "The company has no country set. Set the country in the company settings, then print the invoice again." (its Arabic waits for the native review).
   - A supplier whose country is given and is not the UAE, billing in AED, keeps its ERP-007 neutral print, as before CMP-046. The UAE layout refuses that supplier, so refusing the neutral print as well would leave it with no invoice print. Egypt and Qatar are the first markets sold (ADR-0076).
   - The branded neutral print keeps its ERP-016 round-6 rule and refuses any AED invoice, with a message that does not point at the UAE layout.
   - Q-553 can be read either way here. This ADR settles the reading as "UAE suppliers" for ERP-007, and both founders confirm it by accepting this ADR.

## Alternatives rejected
- **Refuse every AED invoice in ERP-007's neutral print.** A non-UAE supplier billing in AED would lose its only invoice print, and the UAE layout cannot serve it.
- **Recompute VAT on the page, or print the computed figure.** ADR-0031: the engine is the one authority for amounts. The layout compares and refuses.
- **Read (c) loosely (name and address only when the recipient is registered).** The Arabic text does not support it, and the stricter reading is safe until a lawyer says otherwise.
- **Put the layout in the country pack now.** The pack holds declarative metadata only, and the UAE is outside the sold scope until `AE-release` passes.

## Consequences
- The UAE layout refuses a VAT total more than one fils away from the lines at their rates, any VAT on lines that carry none, a 0% line hiding an exempt supply, a malformed TRN, and a recipient registration not stated as a real true or false (`1`, `0` or `"yes"` are refused, so a buyer stated as registered never prints without its TRN).
- Callers must send more facts: the case flags, the supply date, `vat_registered`, `vat_category` and the TRN pattern. The adapter does not send them yet; routing it is later CMP-046 work.
- **The adapter must send the country as `AE`.** A free-text country such as 'Dubai, UAE' is now refused by both the UAE layout and the neutral layout, so no UAE invoice renders until the caller sends `AE` (Eldon's line-by-line item 24 at 134caa5d).
- Still to do before any tenant uses the layout:
  - native Arabic review of the three labels (ADR-0033);
  - the lawyer's answer on (h), and confirmation of (c) (RULES 33);
  - accountant review (ADR-0031 condition 3);
  - the discount mapping of the adapter (round-1 finding L3);
  - routing, and the AE pack `templateRef`;
  - `AE-release` (ADR-0104).
- **Row-wise tax rounding can refuse a correct invoice.** With the engine's default (tax summed unrounded and rounded once, which the ERP-014 property tests assert on the bench), the total VAT is always within one fils of the lines at their rates. If a UAE site rounds tax per row, each line can drift up to half a fils: three lines of 10.10 at 5% with VAT 1.53 (exact sum 1.515) are refused. Tax-inclusive prices may drift the same way (UNVERIFIED). This fails closed and the tolerance is not widened. Before routing, either the router asserts that row-wise rounding is off for UAE sites, or the caller states the rounding mode and a wider tolerance is decided then, in its own change.
- **Routing items** (settle before any caller sends UAE invoices here):
  - the adapter's discount mapping (round-1 finding L3);
  - the adapter sends `amendment_reason` from the invoice remarks and none of the case flags, so today every routed invoice would be refused (fail closed); the router must send the flags as real booleans and drop the remarks fallback for this layout;
  - the line rate is only checked to be a fraction from 0 to 1, so a 15% `S` line with a matching total prints; the router should pass the AE pack's standard rate, as it passes the TRN pattern, and refuse other `S` rates;
  - the row-wise rounding check above.
- Open follow-up (fail-open paths not yet closed):
  - A non-AED payload sent directly to a neutral renderer with no supplier country still prints neutral. On the engine, the installed print refuses a blank Company country, and ERP-007 refuses AED with no supplier country. Closing it in every renderer needs the owners of the ERP-007, ERP-016 and CMP-005 neutral test samples to add a supplier country first.
  - A supplier country that is given but not recognised as the UAE (for example `-`, a misspelt emirate or a spelling not in the list) is treated as a country outside the UAE and prints neutral in ERP-007's own print, in any currency including AED. The normalisation above narrows it; it does not close it. On the engine the Company country is a pick-list value (UNVERIFIED), so the installed print is closed in practice. Closing it fully means refusing every country that does not resolve to a known code, which needs the same neutral sample owners first.
- Plan ID: CMP-046.

## Supersedes
none (records Q-553's answer for CMP-046 and settles its ERP-007 reading).
