# UAE tax invoice: required contents (CMP-046, Q-553)

Sources for the branded UAE tax invoice layout (`tax_invoice_ae`, `apps/engine/change_engine/change_engine/print_formats/uae_tax_invoice.py`). Not legal advice: a UAE tax lawyer confirms before this drives scope (RULES 33).

## Sources (both accessed 2026-12-16)

| Text | URL | Pages for Art. 59 | SHA-256 of the file fetched |
|---|---|---|---|
| Cabinet Decision No. 52 of 2017 and its amendments, English, Ministry of Finance consolidated text. It is marked "This is not an official translation". | https://mof.gov.ae/wp-content/uploads/2026/10/Cabinet-Decision-No.-52-of-2017-of-the-Executive-Regulation-of-Federal-Decree-Law-No-8-of-2017-and-its-amendments_En.pdf | 48-50 (Q-553 cites pp. 48-51 of the same file; the last page is UNVERIFIED, not re-read) | `04165149a9fde3b0bd2ed33476b244e2e31fdd838d701113347b0924655f8c97` |
| The same text in Arabic, the binding language. | https://mof.gov.ae/wp-content/uploads/2026/10/Cabinet-Decision-No.-52-of-2017-of-the-Executive-Regulation-of-Federal-Decree-Law-No-8-of-2017-and-its-amendments_Ar.pdf | 44 | `bef124d54d0c2139c5dbe3c262ff66553a4eb582323d87a6776327b67504fa51` |

- **Version.** The consolidation runs up to Cabinet Decision No. 149 of 2026 (effective 2026-10-01, UNVERIFIED). Q-553 cites the same file name and was accessed on 2026-11-26.
- **Amendments to Art. 59.** Its footnotes name only Cabinet Decisions 100/2024 and 100/2025. Decision 149/2026 amends Art. 60(1)(a) and leaves Art. 59 alone. The Art. 59 list in Q-553 therefore still matches.

## Art. 59(1): what the full tax invoice must show, and how the layout shows it

| Item | Requirement | Layout |
|---|---|---|
| a | The words "Tax Invoice" ("فاتورة ضريبية" in the Arabic text) | Header title in Arabic and English. The verifier checks both. |
| b | Supplier name, address and TRN | Seller card. Name, address and TRN (رقم التسجيل الضريبي) are all required. Every supplier country field must name the UAE exactly: a known spelling or an `AE-xx` code. |
| c | Recipient name, address, and TRN where registered | Buyer card. Name and address are required. The caller states `vat_registered` as a real true or false (`1`, `0` or `"yes"` are refused): true needs the TRN, false refuses one. See the note on reading (c) below. |
| d | Sequential or unique invoice number | Invoice number (required). |
| e | Issue date | Issue date (required, YYYY-MM-DD). |
| f | Supply date if it differs | The caller must state `supply_date`; the row prints only when it differs from the issue date. |
| g | Description of goods or services | Line description (required). |
| h | Per line: unit price, quantity, tax rate, and amount payable in AED | Line columns. AED invoices only. Each line's `vat_category` must be `S` (rate above 0) or `Z` (rate 0). The amount column is open for the lawyer: see below. |
| i | Any discount | Discount column, plus a discount row in the totals. |
| j | Gross amount payable in AED | Grand total. |
| k | Tax in AED, with the exchange rate if converted | Total VAT. AED invoices only, so no exchange rate is printed. The engine's total VAT must equal the line amounts times their rates within one minor unit (one fils); otherwise the invoice is refused, never corrected (ADR-0031). When the lines carry no VAT (zero-rated only), the total VAT must be exactly zero. |
| l | Reverse-charge statement with the Decree-Law reference | Not built. The payload must state `reverse_charge: false` (fail closed); `true` is refused (`uae_reverse_charge_unsupported`). |

**Reading of (c).** The Arabic reads "اسم وعنوان المتلقي أو المستلم ورقم التسجيل الضريبي الخاص به في حال كان مسجلاً". In this reading, "if registered" governs only the TRN. The English text can be read either way, so the layout requires the recipient's name and address on every full tax invoice, which is the stricter reading. UNVERIFIED until the lawyer confirms.

## Not built in this slice (refused with a stable code)

- **Simplified tax invoice** (Art. 59(2), (5)): `uae_simplified_tax_invoice_unsupported`.
  - The AED 10,000 limit in Art. 59(5)(b) is an effective-dated value that belongs in the AE country pack.
  - Art. 59(16) says clauses 2, 3, 5, 7, 8 and 15 do not apply once the tax invoice is an electronic invoice, whether mandatory or voluntary. A simplified invoice therefore needs the company's e-invoicing status first.
- **Currencies other than AED**: `uae_tax_invoice_currency_unsupported`. Art. 59(1)(h), (j) and (k) need the engine's AED amounts and the exchange rate, and the renderer never converts amounts (ADR-0031).
- **Invoices raised by the buyer** (Art. 59(9), title "Tax Invoice raised by buyer"): `uae_buyer_raised_invoice_unsupported`. This refusal depends on the caller sending `raised_by_buyer`, which nothing sends yet.
- **Tax credit and debit notes** (Art. 60): `uae_tax_note_unsupported`.
- **Supplies treated as made in an Implementing State** (Art. 59(12)): `uae_implementing_state_supply_unsupported`. **Agent invoices** (Art. 59(11)): `uae_agent_invoice_unsupported`.
- **Stated as false, never assumed.** `reverse_charge`, `raised_by_buyer`, `agent_supply` and `implementing_state_supply` must each be `false` in the payload. Only a real `true` is refused with the case's code; a missing or other value (`1`, `"yes"`, a blank) is refused as not stated, so a later caller cannot print one of these supplies by leaving a flag out. Nothing sends these flags yet.
- **Other VAT treatments**: a line with a category other than `S` or `Z` (for example exempt `E`, out of scope `O`), or with an exemption reason, is refused rather than printed as a plain 0% line.
- **Notes, terms and references to an earlier invoice** (`notes`, `terms`, `preceding_invoice_reference`, `amendment_reason`) are refused, because this layout does not print them.
- **TRN format**: Art. 59 sets none. The caller passes the AE country pack's `tax.vatNumberPattern` (`^[0-9]{15}$`, labelled UNVERIFIED in the pack's evidence) and every TRN on the page must match it in full. The error does not repeat the value, which can be personal data.
- **Document discount with mixed rates**: a document discount that the engine has not spread onto the lines cannot be checked against lines with different VAT rates, so it is refused.

## Open for the lawyer

- **Line amount in (h), with or without VAT.** Not decided. Neither text says. The wording leans towards including VAT: (h) uses "المبلغ المستحق دفعه" and (j) uses "المبلغ الإجمالي المستحق دفعه" for the overall total. The column keeps its current label ("Amount") and prints the engine's line amount before VAT. A UAE tax lawyer must answer before any tenant uses this layout.
- **Reading of (c)**, above: only needed to relax the stricter reading.
- **Arabic labels**: the title, TRN and supply-date labels follow the Arabic text, but they are unreviewed under ADR-0033. Outside dev and test the layout is refused until a native speaker approves them.

## Neutral print

- **UAE supplier.** Refused in neutral mode with `uae_tax_invoice_mode_unavailable`, both by ERP-007's own print and by the branded neutral print. Supplier country spellings are normalised before the check: case, dots, brackets, extra spaces and invisible Unicode format characters (such as a right-to-left mark) are ignored, and `AE`, `ARE`, `784`, `UAE`, "United Arab Emirates", "Emirates", the Arabic names and any `AE-xx` emirate code all count. A longer value also counts when it contains `UAE`, `EMIRATES`, "امارات" or "إمارات" (Arabic marks such as the shadda ignored, ه accepted for ة), or an emirate's name as a whole word, for example `UAE - Dubai`, `Dubai, UAE`, `United Arab Emirates (UAE)` or `Abu Dhabi`. Saudi Arabia, Qatar or Egypt never match. The top-level and address `country_code`, `country` and `country_name` are all read.
- **Unrecognised supplier country.** A country that is given but not recognised as the UAE (for example `-`) is treated as outside the UAE and prints in neutral mode, in any currency. ADR-0125 lists it as an open follow-up.
- **Blank supplier country.** On the engine, the installed print refuses a neutral invoice whose Company has no country ("The company has no country set. Set the country in the company settings, then print the invoice again."), as it already refuses when the Company record cannot be loaded. ERP-007's own print also refuses an AED invoice whose supplier has no country. A non-AED payload sent straight to a renderer with no supplier country still prints in neutral mode: refusing it would break the existing neutral samples (QAR, no country), whose owners would have to add a supplier country first.
- **AED invoice from a supplier outside the UAE.** ERP-007's own print keeps printing it in neutral mode when the supplier's country is given and is not the UAE, as before CMP-046, because the UAE layout refuses that supplier and nothing else can print it. The branded neutral print still refuses any AED invoice (ERP-016 round 6), with a message that does not point at the UAE layout. Which print such a supplier should get is for the founders to settle in the CMP-046 ADR (RULES 42).
- Nothing routes a UAE company to the new layout yet. Until something does, the installed invoice print on a UAE site shows this error instead of a neutral invoice, which is what Q-553 intends (fail closed).
