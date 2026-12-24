# UAE tax invoice: required contents (CMP-046, Q-553)

Sources for the branded UAE tax invoice layout (`tax_invoice_ae`, `apps/engine/change_engine/change_engine/print_formats/uae_tax_invoice.py`). Not legal advice: a UAE tax lawyer confirms before this drives scope (RULES 33).

## Sources (both accessed 2026-12-16)

| Text | URL | Pages for Art. 59 | SHA-256 of the file fetched |
|---|---|---|---|
| Cabinet Decision No. 52 of 2017 and its amendments, English, Ministry of Finance consolidated text. It is marked "This is not an official translation". | https://mof.gov.ae/wp-content/uploads/2026/10/Cabinet-Decision-No.-52-of-2017-of-the-Executive-Regulation-of-Federal-Decree-Law-No-8-of-2017-and-its-amendments_En.pdf | 48-50 (Q-553 cites pp. 48-51 of the same file; the last page is UNVERIFIED, not re-read) | `04165149a9fde3b0bd2ed33476b244e2e31fdd838d701113347b0924655f8c97` |
| The same text in Arabic, the binding language. | https://mof.gov.ae/wp-content/uploads/2026/10/Cabinet-Decision-No.-52-of-2017-of-the-Executive-Regulation-of-Federal-Decree-Law-No-8-of-2017-and-its-amendments_Ar.pdf | 44 | `bef124d54d0c2139c5dbe3c262ff66553a4eb582323d87a6776327b67504fa51` |

- **Version.** The consolidation runs up to Cabinet Decision No. 149 of 2026 (effective 2026-10-01, UNVERIFIED). Q-553 cites the same file name and was accessed on 2026-11-26.
- **Decree-Law (CMP-046 slice 2, accessed 2026-12-24).** Federal Decree-Law No. 8 of 2017 and its amendments, English, marked "This is not an official Translation": https://tax.gov.ae/Datafolder/Files/Legislation/2025/Federal%20Decree-Law%20No.%208%20of%202017%20and%20amendments%20-%20publishing%2028%2011%202025.pdf (SHA-256 `264ef5003e5d5c79107ccf130ac60485bd6c69a06fc59957166ecbf49215f120`). Read: Art. 3 (standard rate 5%), Art. 25 and 26 (date of supply), Art. 27(3) (place of supply of exported goods), Art. 48(3), (4) and (8) (domestic reverse charge), Art. 65, 66 (document for a supply treated as made in an Implementing State) and 67 (tax invoice within 14 days). The Arabic text was not read (UNVERIFIED).
- **Executive Regulation, further articles (CMP-046 slice 2, accessed 2026-12-24).** The English file in the table above, same SHA-256: Art. 19 (tax due to the extent of a payment or an invoice), Art. 59(6) (summary tax invoice) and 59(13) (its 14-day periods). The Arabic was not read.
- **Cabinet Decisions on the domestic reverse charge.** No. 91 of 2023, 127 of 2024 and 153 of 2025 are named in Eldon's review of PR #914 (2026-12-23); not read here (UNVERIFIED).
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
- **Invoices raised by the buyer** (Art. 59(9), title "Tax Invoice raised by buyer"): `uae_buyer_raised_invoice_unsupported`. The caller must state `raised_by_buyer`.
- **Tax credit and debit notes** (Art. 60): `uae_tax_note_unsupported`.
- **Supplies treated as made in an Implementing State** (Art. 59(12)): `uae_implementing_state_supply_unsupported`. **Agent invoices** (Art. 59(11)): `uae_agent_invoice_unsupported`.
- **Stated as false, never assumed by the page.** `reverse_charge`, `raised_by_buyer`, `agent_supply` and `implementing_state_supply` must each be `false` in the payload. Only a real `true` is refused with the case's code; a missing or other value (`1`, `"yes"`, a blank) is refused as not stated, so a later caller cannot print one of these supplies by leaving a flag out. The router reads them from the invoice (below). [ADR-0142](../decisions/ADR-0142-uae-tax-invoice-facts-on-the-invoice.md) (accepted by both founders on 2026-12-24) narrows ADR-0125 item 5 here: code may suggest an answer on the draft invoice where the system knows it; the page still reads only stored answers, and posting refuses a blank.
- **Profit margin scheme** (Art. 29): not built, and not detected. Art. 29(7) asks for a tax invoice that states the tax was charged with reference to the profit margin and that leaves out the tax amount. This layout has no such statement and always prints Total VAT. (English text above, accessed again 2026-12-19, same SHA-256; the Arabic was not read, so UNVERIFIED as binding text.) Nothing on the engine's invoice says that a sale is under the scheme, so the router has no fact to refuse on: such a sale with VAT on its lines can print as an ordinary tax invoice with the VAT amount, which Art. 29(7) excludes. A dealer's line without VAT is refused only until someone states a treatment for it. ADR-0142 point 7 plans the profit margin answer on the invoice and makes it a release condition.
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

## Routing the installed invoice print

`print_formats/uae_invoice_routing.py`. The Company record's country decides, never a caller's argument: a country that resolves to exactly `AE` goes to the UAE layout, also when the invoice is in SAR or the caller asks for the Saudi print. A blank country (`company_country_missing`) and a country that only mentions the UAE ("Dubai, UAE", `AE-DU`, "U.A.E.") are refused when the invoice would take the neutral print. They are **not** refused when it takes the Saudi print: with such a country, an invoice in SAR with a Saudi-looking tax number, or a caller that asks for the Saudi print, still gets a Saudi invoice if its data passes the Saudi checks. That was so before the routing and is open. An explicit neutral print of a UAE company is still refused.

**No UAE invoice prints yet.** The router refuses, in the label catalogue's words, everything the layout needs and the posted invoice does not say. The layout's own refusals get catalogue words too, under the same codes. Outside dev and test the release switch below stays closed. CMP-046 slice 2 ([ADR-0142](../decisions/ADR-0142-uae-tax-invoice-facts-on-the-invoice.md), accepted by both founders on 2026-12-24; its code is PR #916) adds the first of two missing pieces; slice 3 adds the second, which stays closed until its file is reviewed:

1. **Fields that state the facts.** The engine has no field for them (checked in the source of the pinned version: its UAE setup puts `reverse_charge` on purchase documents only). In PR #916 a patch that runs once per site installs these Sales Invoice fields on every site. Code suggests their defaults on a UAE company's draft, where the system knows the answer, and leaves every answer in doubt blank. At posting it fills nothing and refuses a blank or contradicting answer; the engine locks the fields after posting (ADR-0142 point 1). Until PR #916 merges, the router on `main` still reads the older names `custom_supply_date` and `custom_buyer_vat_registered`:

   | Field | Answer | Fact | Default |
   |---|---|---|---|
   | `custom_uae_supply_date` | date | Date of supply, Art. 59(1)(f) | blank: refused at posting until entered; a date after the posting date is refused (Decree-Law Art. 25); more than 14 days before the posting date gives a warning, not a refusal (Art. 67(1)) |
   | `custom_uae_buyer_vat_registered` | Yes / No | Recipient registered, Art. 59(1)(c) | Yes only with a TRN on the invoice and a UAE billing address; otherwise blank, never No |
   | `custom_uae_reverse_charge` | Yes / No | Art. 59(1)(l) | No only when the buyer is answered not registered and the billing and delivery addresses are in the UAE; otherwise blank (Decree-Law Art. 48(3), (8)) |
   | `custom_uae_raised_by_buyer` | Yes / No | Art. 59(9) | No |
   | `custom_uae_agent_supply` | Yes / No | Art. 59(11) | No |
   | `custom_uae_implementing_state_supply` | Yes / No | Art. 59(12) | No only when the billing and delivery addresses are in the UAE; otherwise blank (Decree-Law Art. 27(3), 66) |

   Blank means nobody answered, so each is a choice with a blank option, not a tick box. Only an empty answer is filled; an answer in another spelling is left for the check, which refuses it. A seventh, hidden field will record whether each answer came from code or a person; code renews only its own suggestions and asks all five again for a new customer or an amendment. A customer abroad may be answered not registered with a foreign VAT number on file, which the page does not print as a TRN. The page reads the stored answers and never fills a default. The UAE print will also refuse an invoice with an allocated advance or with lines from more than one delivery note (one date of supply cannot state them), and will print only the TRN the posted invoice carries.
2. **The standard VAT rate.** Both founders chose on 2026-12-24 where it comes from: one reviewed UAE VAT file (ADR-0142 point 3, option C; Q-945). The pack still holds no rate (Q-657, ADR-0071 section 3.4; the CMP-029 pack checks refuse rates). CMP-046 slice 3 builds it:
   - **The file.** `apps/engine/compliance/uae/vat_treatments.json` records the standard rate as text (`"0.05"`), valid from 2018-01-01 with no end, with its source: Decree-Law Art. 3 (p. 8) and Art. 85 (p. 40, in effect as of 2018-01-01), the English file above, same SHA-256, read again on 2026-12-24. The Arabic text was not read (UNVERIFIED). The file is a draft until the accountant (ADR-0031 condition 3) and the lawyer (RULES 33) sign; only then may its status become `reviewed`.
   - **The reference.** The AE pack's `tax.taxCodesRef` names that file (pack version 0.1.0 edited in place: it is `tested`, never released, and has no release checklist). `print_formats/uae_vat_rates.py` follows it: the reference must equal the one allowed path exactly (no free path, no `..`, no absolute path, no other country's file, no network); the file is read strictly (an unknown or missing field, a duplicate key, a wrong type, any JSON number or two rates valid on one date refuse it).
   - **The print.** The rate valid on the invoice's date of supply is compared with each taxed line's posted rate; nothing is recomputed or corrected. A missing, unreadable or draft file, or a rate whose evidence is not `VERIFIED-OFFICIAL`, refuses the line (`uae_standard_rate_unavailable`), with no dev or test exemption; a date with no recorded rate refuses it too (`uae_standard_rate_not_in_force`). A rate written into the pack is never read.
   - **Posting.** Once the file is reviewed, posting refuses a taxed line whose rate is not the file's rate on the date of supply, or whose rate cannot be read (`uae_vat_rate_not_standard`). Without a usable rate posting is not refused; the print refuses such an invoice, as before. A line's rate is read as the print reads it: the line's own rate, else the first tax row with a rate. Another charge before the VAT row (freight at 0, a fee at another rate) therefore misleads this check both ways; how the VAT row is told apart must be settled before the file may be marked `reviewed`.
   - **On the engine.** The engine app is installed without the rest of the repository; the dev bench mounts only the engine app and `components/`, so the file is not found there and the line is refused. The Saudi VAT file does not reach the engine either: only a test reads it. Shipping the file to the engine is release work.

| Refused by the router | Code |
|---|---|
| A draft or cancelled invoice | `uae_invoice_not_posted` |
| No supply date, registration answer or special-case answer | `uae_supply_date_missing`, `uae_buyer_registration_missing`, `uae_special_cases_missing` |
| A supply date that is not a date | `uae_supply_date_invalid` |
| No company or customer name, or an address with no street, district or city | `uae_supplier_details_missing`, `uae_buyer_details_missing` |
| A company TRN that is missing or does not match the pack's pattern | `uae_supplier_trn_invalid` |
| A customer TRN that does not match the pattern, or that disagrees with the registration answer | `uae_buyer_trn_invalid`, `uae_buyer_trn_missing`, `uae_buyer_trn_unexpected` |
| A line without VAT and without a stated treatment. See the note on zero-rated lines below | `uae_vat_treatment_not_stated` |
| An exempt or out-of-scope line, an exemption reason, or a treatment that does not match the line's rate | `uae_vat_treatment_unsupported` |
| Prices that include VAT. The engine's unit price then includes VAT and its line amount does not, so quantity times price is not the amount | `uae_tax_inclusive_prices_unsupported` |
| Terms (also an image or a table without words), or a stated amendment reason | `uae_terms_unsupported`, `uae_amendment_reason_unsupported` |
| An item discount, or a price below the list price. The engine's price is already net, so the page would show 0.00 (Art. 59(1)(i)) | `uae_item_discount_unsupported` |
| An invoice discount taken off the total with VAT: the page would show only its part before VAT | `uae_discount_after_vat_unsupported` |
| A rounded total: the amount due would differ from the printed total (Art. 59(1)(j)). See the note on rounding below | `uae_rounded_total_unsupported` |
| Tax rounded per row, or a setting that cannot be read | `uae_row_tax_rounding_unsupported` |
| No usable rate in the UAE VAT file (missing, unreadable, draft, unverified), no rate on the date of supply, or a line at another rate | `uae_standard_rate_unavailable`, `uae_standard_rate_not_in_force`, `uae_vat_rate_not_standard` |
| The AE pack is missing, cannot be read, is not pack `ae` version `0.1.0` for `AE`, or has no usable TRN pattern or template list | `uae_country_pack_unavailable` |
| Anything else the layout's checks refuse, such as a VAT total that does not match the lines. The exact reason stays on the error's cause | `uae_invoice_details_disagree` |
| Outside dev and test, while the pack's status is not `certified` or `regulated`, or its `templateRef` does not name this layout | `uae_tax_invoice_not_released` |

- The router always asks for the full tax invoice (Art. 59(4)), so a walk-in customer with no address is refused until the simplified invoice exists.
- Invoice remarks are not an amendment reason and are not sent. Terms are read so that they are refused, not dropped without a word.
- **Rounding.** The engine rounds a total to whole units when the currency record has no smallest fraction (`round_based_on_smallest_currency_fraction`, `frappe/utils/data.py`, version 15.131.0), and its country data lists none for the UAE. So AED totals probably round to whole dirhams unless the site turns the rounded total off. The value on a live site is UNVERIFIED.
- **Zero-rated lines.** A line without VAT prints only when its own `custom_vat_category` (or `vat_category`) says `Z`. The print adapter already read that field; nothing installs it, neither this repo nor the engine, so today every line without VAT is refused. The engine's `is_zero_rated` mark is not enough. Where the engine's UAE fields are installed, it sets that mark by itself on an untaxed line, from the item's own record or because the country of the invoice's customer address differs from the company's (`update_itemised_tax_data`, `erpnext/regional/united_arab_emirates/utils.py`, version 15.129.2), for example for goods sold inside the UAE to a customer with a foreign billing address. Who states the treatment, and where, is for the ADR below and the accountant review (ADR-0031 condition 3).
- **Facts read at print time.** The router prints the invoice's own amounts, but the company, its country, the addresses, the Arabic names and the rounding setting are read when the page is printed, not when the invoice was posted. The customer's TRN is too when the invoice itself carries none; PR #916 makes the UAE print read only the TRN on the posted invoice. A reprint can therefore differ from the first print. Company, Customer and Address records are loaded without checking the reader's own rights to them. Both come from the older print adapter; a later slice must settle them before release.
- **Address line 2** prints once on the UAE page. Without fields of their own, the adapter sends it as the building number and again as the district; the router keeps the district. The Saudi and neutral prints are unchanged.
- **Pack read.** The router reads version `0.1.0` of the AE pack file directly, because the pack loader's JSON Schema library is not in the engine image. Outside dev and test it requires the pack status the loader requires in production, `certified` or `regulated`. It does not repeat the loader's other production checks (evidence status, test-only mark, certification records and companion manifest, open go-live blockers, pending references and locked-fact evidence) and does not follow the site's own pack version. The pack's status `tested` and its pending `templateRef` each keep production closed today; both gaps must be settled before that reference changes.
- The pack's `templateRef` stays `pending:ae_tax_invoice_mode`: ADR-0125 item 6 allows the change only after routing, the Arabic review, the lawyer's answer on (h) and `AE-release`, and every item of the list in ADR-0142 point 2. Its value will then be `apps/engine/change_engine/change_engine/print_formats/uae_tax_invoice.py#tax_invoice_ae`.

### The short ADR: ADR-0142

[ADR-0142](../decisions/ADR-0142-uae-tax-invoice-facts-on-the-invoice.md) (accepted by both founders on 2026-12-24) settles the nine points below. The code that installs the invoice fields may merge now. The release switch stays `pending` until every item of the list in its point 2 is closed. The points:

1. The six invoice fields: names, the blank-default Yes / No form, who answers them and when.
2. `templateRef` as the switch the code reads at print time, next to the pack status. ADR-0125 item 6 says only when the reference may change.
3. The standard VAT rate: settled by both founders as option C, one reviewed UAE VAT file named by the pack (Q-945), built in slice 3.
4. The refusals this router added: rounded totals, per-row tax rounding (also when the setting cannot be read), item discounts, discounts after VAT and prices that include VAT.
5. The direct read of pack version `0.1.0`, which checks the pack status but skips the pack loader's other production checks and the site's own pack version.
6. How the treatment of a line without VAT is stated, in which field and by whom, and whether the engine's own mark must agree. With the accountant.
7. The profit margin scheme (Art. 29(7)): how a sale under it is stated, and that it is refused until a layout exists.
8. Which facts are fixed when the invoice is posted, and whose rights apply when the records are read.
9. A blank or inexact company country that still reaches the Saudi print.
