# UAE tax invoice: required contents (CMP-046, Q-553)

Sources for the branded UAE tax invoice layout (`tax_invoice_ae`, `apps/engine/change_engine/change_engine/print_formats/uae_tax_invoice.py`). Not legal advice: a UAE tax lawyer confirms before this drives scope (RULES 33).

## Sources (both accessed 2026-12-16)

| Text | URL | Pages for Art. 59 | SHA-256 of the file fetched |
|---|---|---|---|
| Cabinet Decision No. 52 of 2017 and its amendments, English, Ministry of Finance consolidated text. It is marked "This is not an official translation". | https://mof.gov.ae/wp-content/uploads/2026/10/Cabinet-Decision-No.-52-of-2017-of-the-Executive-Regulation-of-Federal-Decree-Law-No-8-of-2017-and-its-amendments_En.pdf | 48-50 | `04165149a9fde3b0bd2ed33476b244e2e31fdd838d701113347b0924655f8c97` |
| The same text in Arabic, the binding language. | https://mof.gov.ae/wp-content/uploads/2026/10/Cabinet-Decision-No.-52-of-2017-of-the-Executive-Regulation-of-Federal-Decree-Law-No-8-of-2017-and-its-amendments_Ar.pdf | 44 | `bef124d54d0c2139c5dbe3c262ff66553a4eb582323d87a6776327b67504fa51` |

- **Version.** The consolidation runs up to Cabinet Decision No. 149 of 2026 (effective 2026-10-01). Q-553 cites the same file name and was accessed on 2026-11-26.
- **Amendments to Art. 59.** Its footnotes name only Cabinet Decisions 100/2024 and 100/2025. Decision 149/2026 amends Art. 60(1)(a) and leaves Art. 59 alone. The Art. 59 list in Q-553 therefore still matches.

## Art. 59(1): what the full tax invoice must show, and how the layout shows it

| Item | Requirement | Layout |
|---|---|---|
| a | The words "Tax Invoice" ("فاتورة ضريبية" in the Arabic text) | Header title in Arabic and English. The verifier checks both. |
| b | Supplier name, address and TRN | Seller card. Name, address and TRN (رقم التسجيل الضريبي) are all required. |
| c | Recipient name, address, and TRN where registered | Buyer card. Name and address are required; the TRN prints when given. See the note on reading (c) below. |
| d | Sequential or unique invoice number | Invoice number (required). |
| e | Issue date | Issue date (required, YYYY-MM-DD). |
| f | Supply date if it differs | Supply-date row, printed only when it differs from the issue date. |
| g | Description of goods or services | Line description (required). |
| h | Per line: unit price, quantity, tax rate, and amount payable in AED | Line columns. AED invoices only. |
| i | Any discount | Discount column, plus a discount row in the totals. |
| j | Gross amount payable in AED | Grand total. |
| k | Tax in AED, with the exchange rate if converted | Total VAT. AED invoices only, so no exchange rate is printed. |
| l | Reverse-charge statement with the Decree-Law reference | Not built. The payload must state `reverse_charge: false` (fail closed); `true` is refused (`uae_reverse_charge_unsupported`). |

**Reading of (c).** The Arabic reads "اسم وعنوان المتلقي أو المستلم ورقم التسجيل الضريبي الخاص به في حال كان مسجلاً". In this reading, "if registered" governs only the TRN. The English text can be read either way, so the layout requires the recipient's name and address on every full tax invoice, which is the stricter reading. UNVERIFIED until the lawyer confirms.

## Not built in this slice (refused with a stable code)

- **Simplified tax invoice** (Art. 59(2), (5)): `uae_simplified_tax_invoice_unsupported`.
  - The AED 10,000 limit in Art. 59(5)(b) is an effective-dated value that belongs in the AE country pack.
  - Art. 59(16) says clauses 2, 3, 5, 7, 8 and 15 do not apply once the tax invoice is an electronic invoice, whether mandatory or voluntary. A simplified invoice therefore needs the company's e-invoicing status first.
- **Currencies other than AED**: `uae_tax_invoice_currency_unsupported`. Art. 59(1)(h), (j) and (k) need the engine's AED amounts and the exchange rate, and the renderer never converts amounts (ADR-0031).
- **Invoices raised by the buyer** (Art. 59(9), title "Tax Invoice raised by buyer"): `uae_buyer_raised_invoice_unsupported`. This refusal depends on the caller sending `raised_by_buyer`, which nothing sends yet.
- **Tax credit and debit notes** (Art. 60): `uae_tax_note_unsupported`.
- **Supplies treated as made in an Implementing State** (Art. 59(12)) and **agent invoices** (Art. 59(11)): no payload flag exists yet, so these are not detected.
- **TRN format**: not checked, because Art. 59 sets none.
- **Line amount in (h)**: the line amount column prints the engine's line amount before VAT. Whether "amount payable" in (h) has to include the tax is UNVERIFIED.
- **Arabic labels**: the title, TRN and supply-date labels follow the Arabic text, but they are unreviewed under ADR-0033. Outside dev and test the layout is refused until a native speaker approves them.

## Neutral print

A UAE supplier or an AED invoice is refused in neutral mode with `uae_tax_invoice_mode_unavailable`. This applies both to ERP-007's own print and to the branded neutral print. Nothing routes a UAE company to the new layout yet. Until something does, the installed invoice print on a UAE site shows this error instead of a neutral invoice, which is what Q-553 intends (fail closed).
