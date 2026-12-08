# KSA accounting and VAT: accountant review 1 (record)

Status: Record of an outside review. UNVERIFIED: every legal claim attributed to the reviewer (articles, guidelines and thresholds named below, cited without URLs) is the reviewer's statement, not confirmed law, until we read the cited texts ourselves. Reviewed means answered by the reviewer; proposed means a plan-row change that needs founder adoption, and neither is implemented. This sign-off covers the question pack only, not later tax or payroll maths (ADR-0031 condition 3 stays).

Plan IDs: CMP-010 (KSA VAT return, the row this review mainly serves), CMP-006 (chart and tax codes, done). Follow-up rows: CMP-065 to CMP-068, LEG-026 and LEG-027 (section 6).

## 1. Provenance

First external accountant review. Founder decision (Eldon, 2026-12-06): this review is accepted as the accountant sign-off for the pack. The founder states the reviewer is a licensed CPA, internationally and in Saudi Arabia (licence details not held in the repo). No separate written sign-off was requested. The reviewer is named nowhere in the repo.

- **Form.** A CSV of 92 answer rows (columns ID, Section, Covers pack items, Item, Our assumption, Answer, Comment), held by Eldon outside the repo and never committed. The reviewer's own note says it was prepared with AI assistance and checked against ZATCA and other official texts the reviewer read on 2026-11-26.
- **"Reviewer states"** means the reviewer said it and cited the source named. We have not opened the cited articles or guidelines ourselves.
- **Question pack.** The pack the IDs refer to is not stored in the repo. Its content is visible in the `Item` and `Our assumption` columns. Our mapping from pack questions to repo questions is by content (inferred): Q1 to Q-601; Q2 to Q6 to Q-8; Q12 to Q15 to Q-267; Q16 to Q-615; Q17 to Q-616; Q18 to Q-617; Q19 to Q-618; Q20 to Q-619; Q21 to Q-620; Q22 to Q-621; Q23 to Q-622; Q24 to Q-623; Q25 to Q-624; Q26 to Q-625; Q27 to Q-626; Q28 to Q-628. Design owners: [ksa-vat-return.md](ksa-vat-return.md) (CMP-010) and [ksa-coa-and-tax-codes.md](ksa-coa-and-tax-codes.md) (CMP-006).
- **Cites used by the reviewer:** VAT Implementing Regulations ("Art."); ZATCA Tax Invoicing guideline (May 2026); Correction guideline (May 2026); Imports and Exports guideline (2nd ed., May 2026); E-Invoice XML Implementation Standard v1.2 (BR-KSA rules); E-Invoicing Detailed Guidelines v2; Law of Commercial Books; Companies Law 2022 (Royal Decree M/132); Labor Law Art. 84; IASB IFRS for SMEs (3rd ed., Feb 2025).

## 2. Counts

92 rows. Answers: OK 39, Agree 3, Change 19, Disagree 1, Not sure 2. The 28 option-style rows (Q1 to Q28) chose an option letter instead: 8 of them chose a different option from our recommendation (Q3, Q6, Q9, Q13, Q21, Q22, Q27, Q28), plus Q10 "Other", Q15 "map them as you tell us", Q16 "Not sure", Q11 and Q23 (no recommendation from us).

## 3. Per-ID record

Columns: **Ours** = our assumption in short. **Answer** = OK, Change, Agree, Disagree, Not sure (or the option chosen). **Reviewer states** = substance with its cited source. **Product change** = what it would change, if we adopt it (a proposal; nothing is adopted by this record).

### 3.1 Basics and posting model (section 2)

| ID | Ours | Answer | Reviewer states (source) | Product change |
|---|---|---|---|---|
| A1 | Accrual only, SAR 2 decimals; cash basis refused | OK | Fine as a product limit but not the law: cash basis exists for supplies up to SAR 5,000,000 on application (Art. 46). Convert foreign currency at the SAMA rate on the date tax becomes due. Records kept in Arabic (Art. 66(3); Law of Commercial Books Art. 1). | Wording: "not supported", never "not allowed". FX rate rule and Arabic records to CMP-068. |
| A3 | IFRS for SMEs as adopted in KSA; 2015 vs 2025 edition | OK | IFRS for SMEs as endorsed by SOCPA is the default for non-publicly-accountable companies; full IFRS for listed and publicly accountable ones. IASB: 3rd edition (Feb 2025) applies from 2027-01-01, early use allowed. **Could not confirm SOCPA's endorsement and Saudi date from a SOCPA document.** | Keep the 2015 edition as default until SOCPA's notice is on file (LEG-027). |
| A5 | Perpetual, moving average; delivery posts cost of sales | OK | Allowed by IFRS for SMEs s.13. Add: lower of cost and estimated selling price less costs to sell, so an inventory write-down allowance account and expense are needed. Returned goods reverse cost of sales at cost originally issued. | Allowance account (CMP-065); return at original cost (CMP-066). |
| A6 | Standard posting model; categories S, Z, E, O | OK | Matches ZATCA code list (XML std v1.2 s.11.2). Missing: an advance payment creates a tax point and needs its own tax invoice (earlier of supply, invoice or payment). Out-of-scope lines need free-text reason (VATEX-SA-OOS). | Advance VAT posting (CMP-066). Out-of-scope reason text check (CMP-068). |
| A9 | A person approves postings; issued invoices never edited or deleted | OK | No comment. | None. |
| A10 | Half-up per category and rate; return only adds issued figures | OK | XML std v1.2 s.10: half-up, totals at 2 decimals, category VAT at document level. Tax Invoicing guideline 4.2.4: rounded invoice figures are the figures used in the return. BR-KSA-F-04: all document amounts positive, so credit notes carry positive amounts. | None; supports the current rule. |

### 3.2 Chart of accounts (section 3)

| ID | Ours | Answer | Reviewer states (source) | Product change |
|---|---|---|---|---|
| C-STD1 | Standard asset accounts (1000 to 1230) | Change | Acceptable. Add petty cash, other receivables, employee advances and loans, refundable deposits, intangibles with accumulated amortisation. Arabic: use "استهلاك" not "إهلاك" (1220 "مجمع الاستهلاك"); 1210 "العقارات والآلات والمعدات" (or "الممتلكات والآلات والمعدات"); 1131 "مخصص الهبوط في قيمة الذمم المدينة"; 1230 "أعمال رأسمالية تحت التنفيذ". **Reviewer could not open SOCPA's Arabic text.** | Add accounts (CMP-065). Arabic names stay "needs a native Saudi accountant" (Q-812). |
| C-STD2 | Standard liability, income, expense accounts | Change | Add now: accrued salaries and wages, GOSI payable, end-of-service provision (non-current), zakat payable and expense, withholding tax payable, other payables, short-term bank facilities, due to and from owner or related parties, salaries and wages expense, rent expense. 5230 Arabic "مصروف الاستهلاك". 5260 and 5130 are clearing accounts that should net to zero each period: rename so nobody posts by hand. Consider showing 4200 as a deduction from revenue and moving 5270 and 5340 out of operating expenses. | CMP-065; statement presentation to a later report row, not adopted here. |
| C-STOCK | 1140, 5110, 5120, 5130, 2120, 2130 | OK | Add an inventory write-down allowance (for example 1141) and goods in transit. Review 2120 and 2130 each period end: old uninvoiced receipts are accruals, not trade payables. | CMP-065; period-end review prompt noted for CMP-066. |
| C-VATIN | Input VAT accounts 1150 to 1153 | OK | Add a way to treat blocked input VAT (Art. 50: entertainment, non-mandatory staff catering and medical insurance, restricted vehicles with fuel and upkeep): to expense or asset cost, not to 1151. | Blocked-VAT treatment (CMP-065 accounts; CMP-010 revision for Box 7). |
| C-VATOUT | 2210 carries S, Z and E; 2220 reverse charge | OK | No comment. | None (Q4 same). |
| C93 | 2230 settlement; refund due a current asset | OK | At each period end clear 2210, 2220, 1151 to 1153 into 2230; a debit balance is a current asset (VAT recoverable) carried forward or refunded within five years (Art. 69). | Period-end clearing entry noted for CMP-066. |
| C-ADV | 2150 and 1170 not linked by default | Change | Link as defaults. A customer advance is a VAT tax point needing its own tax invoice (Tax Invoicing guideline, example 17). Suggested: receipt before invoice to 2150 with output VAT on the receipt; final invoice deducts advance and its VAT. Supplier advances to 1170 until the supplier invoice. | CMP-066 (disagrees with our current design). |
| C-OPEN | 1190 temporary opening; 2170 opening round-off; opening stock to 3100 | Change | Keep 1190 and post every opening balance against it, including stock; it must be zero when complete, and go-live blocked if not. Do not credit stock to 3100 Capital (capital must agree with registration and articles). Residual to retained earnings or owner's current account. 2170 is not a liability: move to equity or 5310. | CMP-065 and CMP-066 (disagrees with our current design). |
| C-RND | 5310, 5330, 5340 | OK | Fine. Later split exchange differences into realised and unrealised. | None now. |
| C91 | Equity 3100 to 3300 suit all entity types | Change | Not alike. Sole establishment: owner's capital, current account, drawings, no dividends. LLC: share capital, partners' current accounts, additional contributions, optional reserves, retained earnings, dividends. Joint stock: share capital, premium, treasury shares, optional reserves, retained earnings, dividends payable. Reserve only if the articles provide (Companies Law 2022 Arts. 123 and 177): optional, not mandatory. Rename 3300 by entity type. | Equity by entity type (CMP-065; Q-817 scope). |
| C95 | 58-line chart; no zakat, EOSB, GOSI, salary, withholding | Change | Not acceptable for 10 to 100 staff: the first payroll journal, year-end zakat accrual and non-resident payments cannot be booked. Add as plain accounts, no automation: salaries expense, accrued salaries, GOSI expense and payable, EOSB expense and provision (Labor Law Art. 84), leave accrual, zakat expense and payable, withholding tax payable, owner's current account, other receivables and payables, petty cash, write-down allowance, intangibles. | CMP-065, accounts only. Tension with ADR-0076 item 5 and CMP-049 (zakat is a worksheet we prepare, the company files): see Q-818. |
| C96 | IFRS for SMEs as endorsed by SOCPA; chart supports it | Change | Framework right. The chart does not yet support it for a company with staff: zakat, EOSB, GOSI, accrued salaries, withholding needed from month one and first year end (list under C95). | As C95. |

### 3.3 VAT treatments (section 4)

| ID | Ours | Answer | Reviewer states (source) | Product change |
|---|---|---|---|---|
| D1 | Standard sale Box 1 (2210); purchase Box 7 (1151) | OK | Box 1 "Standard rated domestic sales" (Correction guideline, May 2026, ex. 6). Box 7 carries only purchases with deductible input VAT. | Box 7 excludes blocked VAT (CMP-010 rev). |
| D3 | Medicines zero-rated, Box 3 | OK | Box 3 is zero-rated domestic sales. Item must be on approved Ministry of Health and SFDA lists; keep evidence. | Evidence prompt (CMP-010 rev). |
| D4 | Exports Box 4, incl. services | OK | "Confirmed" for services by ZATCA's own example (Correction guideline ex. 5 and 6, UK consultancy). Keep export evidence; proof of non-GCC residence for services. | None. |
| D5 | Other zero-rated reasons refused until mapped | OK | Refusing is safe until mapped; see Q15 for the map. | See Q15. |
| D6 | Exempt Box 5; out-of-scope no box | Change | Both box placements right. Corrections: real estate is "exempt real estate supplies under Art. 30" (residential letting; sales fall under the 5% Real Estate Transaction Tax, not VAT). Exempt sales must be reported in Box 5 even with no tax invoice (Tax Invoicing guideline, May 2026: domestic exempt supplies need no tax invoice). | Wording; stop refusing exempt sales without e-invoice (CMP-010 rev). See Q28. |
| D8 | Import VAT at customs: 1152, Box 8 | OK | Box 8 amount is customs value plus duty and excise. Evidence: customs declaration in the company's name and proof of payment. | Base definition check (CMP-010 rev). |
| D9 | Reverse charge: 2220 and 1153, Box 9, VAT 0.00 | OK | "Confirmed by ZATCA": Imports and Exports guideline s.6.3: reverse charge reported in Field 9, the form treats input tax as deductible; example shows non-deductible part in Adjustment. Exempt services from abroad not reported. With ZATCA approval, deferred import VAT on goods goes in Field 9. | None. |
| D11 | Refuse partial or no deduction, bad debt, capital assets, free supplies, import VAT via return, late claims | Change | Evidence statement right. Two refusals too strict: (1) blocked purchases (Art. 50) occur monthly: support "not deductible" posting VAT to cost, outside Box 7. (2) Late claims: Art. 49(8) allows deduction up to five calendar years after the calendar year of supply: accept with a note. Others acceptable for v1. | Blocked VAT and late claims (CMP-010 rev). |

### 3.4 E-invoicing (section 5)

| ID | Ours | Answer | Reviewer states (source) | Product change |
|---|---|---|---|---|
| E1 | Legal requirements and rollout; clearance versus reporting unconfirmed | OK | "Confirmed": standard invoices cleared in real time and stamped before sharing; simplified invoices reported within 24 hours (E-Invoicing Detailed Guidelines v2). Wave 25: VAT-able revenue above SAR 187,500 in 2022 to 2025, integrate by 2027-02-01 (ZATCA news page 2026-07-24). Arabic mandatory, other languages may be added, Arabic prevails. QR also required on standard invoices from January 2023. | Wording in e-invoicing docs to be re-sourced by us before relying on it (CMP-068). |
| E5 | Archive retained 6 years | Change | Six years is only the VAT minimum (Art. 66(1)). Capital asset records: Art. 52 adjustment period plus 5 years; real estate at least 15 years; Law of Commercial Books at least 10 years for books and supporting documents. Recommended default 10 years, 15 for real estate, never auto-delete. Storage in the Kingdom or cloud subject to rules; originals kept locally. | Retention default and no auto-delete (CMP-068; check against DAT-001). |
| E9 | Invoice contents and totals rules | Change | Mostly right. Seller address: street, building number (4 digits), district, city, postal code, country code (BR-KSA-09, BR-KSA-37). Standard-invoice buyer: name, address (street, city, country code, BR-KSA-10), VAT number or other ID such as commercial registration (Tax Invoicing guideline 4.2.3). Add supply date if different, document title, invoice type and UUID. Buyer name needed on simplified invoices for private education or healthcare to citizens (BR-KSA-25) and summary invoices (BR-KSA-71). "SAR only" is our choice, not law: other currencies allowed but VAT shown in SAR. Standard invoice for supplies above SAR 1,000 to businesses; simplified for individuals at any value and supplies under SAR 1,000. | Invoice content rules (CMP-068). |
| E15 | Credit and debit notes; 15 days after end of month | OK | "Confirmed": Art. 54 as amended by Board Resolution 01-06-24, in force 2025-04-18. Each note references the original (BR-KSA-56), gives a reason (BR-KSA-17), carries positive amounts (BR-KSA-F-04); one note may cover several invoices of one customer if listed. | None. |
| E17 | Imports, reverse charge, blocked input VAT refused | Change | First two points right (Field 8; Field 9; no tax invoice for reverse charge, keep supplier invoice). Third wrong: Art. 50 items (entertainment, non-mandatory staff catering and medical insurance, restricted vehicles with fuel and upkeep, private use) occur in every trading company: post to expense or asset cost, outside deductible accounts and Box 7. | Same as C-VATIN and D11. |
| E18 | Invoice-level discount as document allowance with category and rate | OK | "Confirmed": XML std v1.2 s.8.3 (BR-32, BR-S-06, BR-Z-06). With more than one category, one allowance per category or the totals will not reconcile. | Check discount split per category (CMP-068). |

### 3.5 VAT return (section 6)

| ID | Ours | Answer | Reviewer states (source) | Product change |
|---|---|---|---|---|
| F1 | Boxes 1, 3, 4, 5, 6 as described | OK | No comment. | None. |
| F2 | Box 2 uncalculated; refuse if any citizen sale | OK | Acceptable for a trading company. Box 2 also covers first-home supplies to citizens. | Note only. |
| F7 | Boxes 7, 8, 9; Box 7 requires same-period supply | Change | Boxes 8 and 9 right. Remove the same-period condition: Art. 49(8) lets the taxpayer deduct later, up to five calendar years after the calendar year of supply, once the invoice is held; use the period in which the company holds the invoice and claims. Box 7 excludes blocked VAT. | CMP-010 rev. |
| F10 | Boxes 10 to 13; 10 and 11 not calculated | OK | Acceptable for v1 if the worksheet says Boxes 10 and 11 are completed by hand; they do not change tax due but ZATCA cross-checks them. Typical: zero-rated purchases; exempt purchases such as residential rent. | Worksheet wording; later row (CMP-067). |
| F13 | Boxes 14 to 16 uncalculated; corrections refuse | OK | SAR 15,000 limit "confirmed" (Art. 63(3) as amended June 2023; Tax Invoicing guideline s.10.4; Correction guideline s.5). Understatement below 15,000: Box 14 of the period of discovery; 15,000 or more: notify within 20 days by amending the original return. Overstatement below 15,000: Box 14 of a later return; larger: Adjustment column of the relevant boxes of a later return, within five years from end of the calendar year. No netting. Box 15 needed by any business in a credit position: support soon. | CMP-067. |
| F16 | Due date last day of next month; calendar month or quarter only | Change | Due date right (Arts. 59 and 62). Period rule too narrow: monthly mandatory above SAR 40 million; quarterly may apply for monthly; Art. 58(7) lets ZATCA direct a period. Take period dates from the taxpayer's ZATCA registration; the first period can be irregular. | Periods from registration (CMP-010 rev; disagrees with our current design). |
| F17 | Purchase adjustment negatives reduce input VAT | **Not sure** | Confirmed for sales boxes only (Correction guideline ex. 6: "negative adjustment of SAR 120,000 to Box 1", positive to Box 4). No official example for Boxes 7 and 8. In Field 9 the guideline enters the non-deductible part as a positive adjustment that produces VAT payable, so on the purchase side a positive adjustment may reduce the deduction, the opposite of our assumption. **Do not fix in code until tested on the live portal with a real purchase credit note.** | LEG-026 test first; no code change. |
| F18 | SAR 15,000 versus 5,000 | OK | SAR 15,000 applies (Art. 63(3) June 2023; guidelines May 2026). Portal hint and ZATCA's English Eighth Edition are out of date. Tested per tax period, not per error (Correction guideline 5.3.1); no netting; exactly 15,000 needs the amendment, notified within 20 days. | CMP-067 uses this rule. |
| F19 | First or stub period filed like any other; refused for now | Change | Our reading right; do not refuse. Own start and end dates as notified by ZATCA, no pro-rating, no special boxes; due by last day of next month (Arts. 59, 62). Frequency change takes effect from next period (Art. 58). Take dates from the ZATCA notice, never compute. | CMP-010 rev. |
| F20 | Earlier-period purchase notes and late claims in Adjustment column | Change | Both handled in the current return, not an amended one; five calendar years (Art. 49(8)). Correct the column rule. Purchase note for an earlier period: in the period the note was issued (Art. 40(6)), Adjustment column of the purchase box if that return was filed. Late claim of a simply late-booked invoice: ordinary Box 7 in the period of claim. Input VAT wrongly left out of a filed return: overstatement, Field 14 below 15,000, else Adjustment (Correction guideline 5.1.1). **The Adjustment column for purchase notes is the reviewer's reading; ZATCA's table covers sales only.** | CMP-010 rev; Q-815. |
| F21 | Exempt sales without e-invoice refused | OK | Yes, Box 5 (Tax Invoicing guideline s.4.1.2). Evidence: contract or lease, commercial invoice or receipt, bank proof, ledger entry, note of legal basis (Art. 29 or 30). No ZATCA letter or return note needed. Compute from the accounting record. | Stop refusing (CMP-010 rev). |
| F22 | Which Arabic text governs | OK | Arabic prevails. Use ZATCA's Arabic regulations including Board Resolution 01-04-23 (June 2023) and 01-06-24 (Gazette 2025-04-18). English PDF is the Eighth Edition, out of date. Secondary sources say "tenth edition, April 2025": **not confirmed on ZATCA's site.** Record edition and download date; recheck the gazette before go-live. | Citing rule for docs; Q-816. |
| G2 | Sales note column and period rules (three cases) | OK | Matches Tax Invoicing guideline s.7.1.1. Simplify: do not refuse a note only for carrying the filing date; ask the user whether the original return was submitted before the note was issued. | CMP-010 rev. |
| G5 | Purchase notes and input timing; cross-period refused | Change | Same-period netting right. Art. 40(6) gives the period for notes; the Adjustment column of Box 7 is the reviewer's reading by analogy. Late claims: accept and flag (Art. 49(8)). | As F20. |
| W1 | Warn but show figures: VAT differs from half-up; late note | OK | No comment. | None. |
| R1 | Refusal list (no figures shown) | Change | Keep most refusals. Change four: (1) exempt sales without e-invoice computed from the record; (2) late input claims accepted with a note; (3) earlier-period purchase notes accepted in the period issued; (4) blocked input VAT supported. Also: a refusal with no figures is harsh; show the worksheet with refused items listed and affected boxes marked incomplete. | CMP-010 rev, including worksheet instead of full refusal (changes the "all or nothing" design in ksa-vat-return.md s.1). |

### 3.6 Worked examples and tests (sections 6 and 7)

| ID | Ours | Answer | Reviewer states (source) | Product change |
|---|---|---|---|---|
| X1 | Box 1: 9,333.33; Adjustment -400.00; VAT 1,340.00 | OK | Arithmetic checked; VAT also equals 15% of (9,333.33 - 400.00) rounded; placement follows ZATCA's guideline table. | None. |
| X2 | Boxes 4, 5, 6 | OK | Checked: 16,333.33. | None. |
| X3 | Boxes 7, 8, 9 | OK | Box 9 VAT nil agrees with Field 9 example. | None. |
| X4 | Box 12: 10,000.00; VAT 1,200.00 | OK | Checked. | None. |
| X5 / H1 | Box 13 = 140.00; due 2026-11-30 | OK | Checked. | None. |
| H2 / H3 | Issued VAT 0.01 off: accept, warn, keep issued figure; Box 13 140.01 and 139.99 | **Not sure** | Behaviour (accept, warn, keep issued figure) reasonable. **Cannot confirm** whether the portal lets the taxpayer enter 1,340.01 or computes 15% of the net itself (1,340.00); if it computes, filed figure is 140.00 and 0.01 stays a rounding difference. For (b) only correctly charged VAT is deductible, so the cautious filing claims 900.00 and expenses 0.01. Test both on the portal first; meanwhile show issued and recomputed VAT side by side. | LEG-026 test; do not fix expected figures yet; side-by-side display (CMP-010 rev). |
| H4 / H5 | Mixed zero-rated invoice: accept if parts add up, refuse otherwise | Agree | XML std requires one VAT breakdown per category and reason; breakdowns add up to invoice total. | None. |
| H6 | Zero-rated private education to a citizen: refuse | Agree | Agree for now. Correct box is Box 2; simplified invoice must carry buyer name and national ID. | Box 2 later. |
| H7 / H8 / H9 | Refuse (a) purchase note on earlier purchase, (b) late claim, (c) import VAT via return | **Disagree** | (c) agree: refuse; approved deferred import VAT is Field 9 not Field 8. (a) and (b) should not be refused: (a) report in October (Art. 40(6)), reducing input VAT in Box 7, in the Adjustment column since September was filed; (b) a 20 September invoice may be claimed in October (Art. 49(8)), in Box 7, flagged as prior-period. | CMP-010 rev; test vectors H7 and H8 change from refusal to acceptance only after the founders adopt the rule. |
| H10 | Tiny-invoice rounding | Agree | Checked: 0.015 to 0.02, 0.0045 to 0.00; totals as shown. | None. |
| P1 / P3 / P6 / P9 | Opening stock credited to 3100 Capital; sale; trial balance; 10% discount 135.00 | Change | Sale, trial balance and discount right. Credit 1190 Temporary Opening, not 3100; 1190 nets to zero when all opening balances are in; capital equals registered capital. | Opening entry (CMP-066; disagrees with our current example). |
| P2 | Delivery: Dr 5110 100, Cr 1140 100 | OK | No comment. | None. |
| P4 | Sale with 15% VAT: 172.50 / 150.00 / 22.50 | OK | No comment. | None. |
| P5 | Receipt then invoice via 2120 | OK | Correct. If invoice price differs from receipt value, the difference adjusts stock (or cost of sales if sold), not 2120. | Price-difference rule (CMP-066). |
| P7 | Stock shortage Dr 5120 / Cr 1140 | OK | Correct. A material shortage should be approved by a person before posting. | Approval limit (CMP-066). |
| P8 / P10 | Credit note cancels VAT sale | OK | Correct. Goods back: Dr 1140, Cr 5110 at cost originally issued. Note references the original and is issued within 15 days after month end. | Return at original cost (CMP-066). |

### 3.7 Open questions Q1 to Q28 (section 8)

| ID | Ours (recommendation) | Answer (option) | Reviewer states (source) | Product change |
|---|---|---|---|---|
| Q1 | Half away from zero for negatives | a (agrees) | BR-KSA-F-04: all document amounts positive, so a credit note rounds as a positive document and mirrors its invoice. | Q-601 answered by the reviewer; founders to record the decision. |
| Q2 | IFRS for SMEs with this chart | a, with comment | Equity by entity type (see C91); reserves optional (Companies Law Arts. 123, 177). | CMP-065. |
| Q3 | a: leave out zakat, EOSB, GOSI, salary, withholding | **b (differs)** | Add placeholder accounts now, no automation (list under C95). | CMP-065. |
| Q4 | One account 2210 | a | No comment. | None. |
| Q5 | 2230; refund a current asset | a | One settlement account is enough; reclassify a debit balance to current assets at reporting date; separate refund receivable only after a formal refund claim. | None. |
| Q6 | a: leave advances unconnected | **b (differs)** | Connect them; customer advances carry VAT on receipt (see C-ADV). | CMP-066. |
| Q7 | No approval for the automatic entry from an approved delivery | a | Provided a named person approves the delivery, cost comes from the system and cannot be typed, and stock adjustments and write-offs above a limit need approval. | Approval limit (CMP-066). |
| Q8 | Zero difference in simulation | a | Zero: fixed rules, so any difference is a defect. | None. |
| Q9 | a: owner alone signs | **b (differs)** | Owner and accountant sign; a rejected result may be re-decided only after the cause is documented; identical inputs give identical result. | Product decision, Q-813. |
| Q10 | Keep 10% threshold | **c Other** | Cannot judge 10% without knowing its base. No percentage tolerance for tax and ledger balances: flag any difference. For management estimates use a percentage and an absolute amount together (for example 5% and a fixed SAR amount, whichever is lower). | Product decision, Q-813. **Reviewer could not confirm.** |
| Q11 | (no recommendation) | b | Keep the line value exact (100.00) and hold unit cost at higher precision (33.333333). | Opening-stock precision (CMP-066). |
| Q12 | a: customs-paid VAT only | a | Right for v1. Paying import VAT through the return needs ZATCA approval (Art. 44) and is reported in Field 9. Evidence: declaration in taxpayer's name and payment reference. | None. |
| Q13 | a: keep refusing partial or no deduction | **b (differs)** | Support at least fully blocked (Art. 50) and a deductible percentage for a business with exempt income, default proportional method (taxable over taxable plus exempt supplies of the preceding calendar year, excluding capital asset sales). Non-deductible VAT to cost. | CMP-067 (percentage); blocked VAT in CMP-010 rev. |
| Q14 | Post 2220 and 1153; net to zero | a | "Confirmed" for reporting: Field 9 both sides net to nil under full deduction (Imports and Exports guideline s.6.3). Partly exempt business: non-deductible base in the Field 9 Adjustment column. | None now. |
| Q15 | a: refuse unmapped reasons | b (map as told) | Recommended map: Box 2 private healthcare and education to citizens (and first homes); Box 3 medicines and medical equipment, qualifying metals, qualified military goods, qualifying means of transport, international transport and related services; Box 4 exports to non-GCC residents. Box 4 for services confirmed by a ZATCA example. **Box 3 placement of transport, means of transport and military goods is the reviewer's reading of box titles; no official text found; confirm with ZATCA before enabling.** | Keep refusing until ZATCA confirms (Q-814). |
| Q16 | Portal uses the same 16 boxes | **c Not sure** | Box numbers and titles verifiable in May 2026 guidelines agree with ours. No live taxpayer account was available, so the on-screen form is unconfirmed. Have a registered taxpayer export a blank return and compare line by line. | LEG-026. |
| Q17 | Portal computes VAT; Box 9 VAT 0.00 | a | Guideline says Field 9 VAT "shall be calculated in the Tax Return" and the form treats input tax as deductible. Whether the taxpayer can overwrite the computed VAT is not stated; test it. | LEG-026. |
| Q18 | Adjustment as a negative number | a, with caveat | Sales side uses signed figures (Correction guideline ex. 6); in Field 9 the non-deductible part is entered positive. Treat the sign per box and confirm on the portal. | LEG-026 (see F17). |
| Q19 | Halalas accepted | a | Tax Invoicing guideline 4.2.4: VAT rounded to nearest halala; same figures used in the return. **Not tested on the live portal.** | LEG-026. |
| Q20 | Out-of-scope never reported | a | No box and not taxable supplies; found no text requiring them reported. Show the total aside as good practice. | None. |
| Q21 | c: refuse all corrections | a (differs) | Understatement below 15,000: Box 14 of period of discovery; 15,000 or more: notify within 20 days via amendment. ZATCA English text inconsistent at exactly 15,000: treat as amendment. Overstatements as in F13. No netting. Refusing is safe until built. | CMP-067. |
| Q22 | a: no period exceptions | **b (differs)** | Art. 58: monthly above SAR 40 million; quarterly may apply for monthly and after two years back, effective next period; Art. 58(7) ZATCA may direct a period; first period can be short. Read from registration. | CMP-010 rev. |
| Q23 | (no recommendation) | a | Art. 40(6): period in which the note was issued; Adjustment column of Box 7 if that return was filed, else netted in Amount. **Column is the reviewer's reading by analogy.** | CMP-010 rev; Q-815. |
| Q24 | Split mixed zero-rated invoice by reason | a | Correct: separate VAT breakdown per category and exemption reason, with reason code for zero-rated (BR-KSA-69). | None. |
| Q25 | 15 days after month end; warn when late | a | "Confirmed": Art. 54 as amended by Board Resolution 01-06-24, in force 2025-04-18; Tax Invoicing guideline s.7.2. | None. |
| Q26 | Name governing text | a | Arabic text of the regulations as published by ZATCA governs; use the consolidated text with Resolutions 01-04-23 and 01-06-24; English PDF out of date. "Tenth edition, April 2025" **not confirmed on ZATCA's site.** Check the gazette before go-live. | Q-816. |
| Q27 | a: refuse late claims | **b (differs)** | Art. 49(8): not more than five calendar years after the calendar year of the supply (example: supply March 2026, claim up to the last period of 2031). Late invoice: Box 7 of the period of claim; wrongly omitted VAT in a filed return: overstatement under Art. 63. Accept with a flag. **Column for a plain late claim not stated in the texts read.** | CMP-010 rev. |
| Q28 | a: keep as is | **b (differs)** | Exempt sales must be reported in Box 5 with or without an e-invoice (Tax Invoicing guideline, May 2026). Evidence: contract or lease, commercial invoice or receipt, ledger entry. Out-of-scope: no tax invoice, not reported; keep total aside with reason. | CMP-010 rev (this row, Q-628, would be answered in the reviewer's view). |

## 4. What the reviewer could not confirm

Open work, tracked in LEG-026, LEG-027 and Q-811 to Q-816.

1. **Box 7 and 8 adjustment sign (F17, Q18):** no official example; the Field 9 example suggests the opposite sign on the purchase side. Live portal test with a real purchase credit note required before any code change.
2. **Portal rounding and entry (H2, Q19, Q17):** whether the portal accepts 1,340.01 or computes 1,340.00, whether halalas are accepted, whether the computed VAT can be overwritten. Live portal test.
3. **Box numbers and labels on the live form (Q16):** the reviewer had no live taxpayer account.
4. **SOCPA:** Arabic account names (C-STD1, C-STD2; the reviewer could not open SOCPA's Arabic text) and the SOCPA endorsement and Saudi effective date for the 2025 edition (A3).
5. **10% review threshold (Q10):** the reviewer could not judge it without a base.
6. **Reviewer readings, not official text:** the Adjustment column for purchase notes and late claims (F20, G5, Q23, Q27); Box 3 placement of transport, means of transport and military goods (Q15).
7. **Edition of the Arabic Implementing Regulations (F22, Q26):** "tenth edition, April 2025" is from secondary sources.

## 5. Where the reviewer disagrees with our current design

Answer Change or Disagree, or an option other than our recommendation. Each is a proposal for the founders, adopted only by a decision of theirs.

| Topic | Our current design | Reviewer states | Rows |
|---|---|---|---|
| Zakat, EOSB, GOSI, payroll, withholding accounts | Left out of v1 (Q-8) | Add as plain accounts now, no automation (C95, C96, C-STD2, Q3) | CMP-065, Q-818 |
| Customer and supplier advances | Not linked by default (Q6) | Link by default; advance is a VAT tax point (C-ADV, A6) | CMP-066 |
| Blocked input VAT (Art. 50) | Refused | Support "not deductible", VAT to cost, outside Box 7 (D11, E17, F7, C-VATIN, R1) | CMP-010 rev, CMP-065 |
| Late input claims (Art. 49(8), five years) | Refused | Accept with a flag; Box 7 of the period of claim (F7, F20, Q27, H7) | CMP-010 rev |
| Opening balances | Opening stock to 3100; 2170 as liability | All via 1190, go-live blocked unless zero; 2170 not a liability (C-OPEN, P1) | CMP-065, CMP-066 |
| Equity by entity type | One set 3100 to 3300 | Three entity types; reserves optional (C91, Q2) | CMP-065, Q-817 |
| Retention | 6 years placeholder | 10 years default, 15 for real estate, never auto-delete (E5) | CMP-068 |
| Filing periods | Calendar month or quarter only | From the ZATCA registration; stubs accepted (F16, F19, Q22) | CMP-010 rev |
| Correction rule at SAR 15,000 | Corrections refused | Build the routes (F13, F18, Q21) | CMP-067 |
| Exempt sales without e-invoice | Refused | Report in Box 5 from the accounting record (D6, F21, R1, Q28) | CMP-010 rev |
| Deductible percentage | Refused | Support a per-purchase percentage (Q13) | CMP-067 |
| Invoice content details | As in pack E9 | Seller address parts, buyer ID, supply date, type, UUID, currency, thresholds (E9) | CMP-068 |
| Purchase notes in an earlier period and H7 refusals | Refused | Accept in the period issued (F20, G5, Q23, H7) | CMP-010 rev |
| Refusal shows no figures | All or nothing | Show the worksheet with refused items and incomplete boxes (R1) | CMP-010 rev |
| Simulation sign-off and thresholds | Owner alone; 10% | Owner and accountant; no percentage for ledger and tax (Q9, Q10) | Q-813 |

Other changes the reviewer proposes: inventory write-down allowance and goods in transit (A5, C-STOCK); return at original cost and an approval limit for stock adjustments (A5, P7, P8, Q7); the "not supported, not allowed" wording and FX rate rule (A1); clearing accounts renamed (C-STD2).

"CMP-010 rev" means the next revision of the [CMP-010 design](ksa-vat-return.md), which the existing doing row absorbs. No new row is added for it.

## 6. Follow-up plan rows

Added to [PLAN.md](../PLAN.md) as `todo`; owners follow the lanes in `scripts/lanes.json` because the code rows touch `apps/engine/` and `components/` (partner lane), and the evidence rows are Eldon's. Gates only, no dates. Not covered by an existing row: CMP-010 (VAT return), CMP-013 and CMP-049 (zakat), CMP-016 (GOSI), CMP-048 and CMP-015 (payroll) and LEG-019 (sign-off route) cover other scope and are unchanged.

| ID | Scope | Gate | Depends | Owner |
|---|---|---|---|---|
| CMP-065 | KSA starting chart revision 2 (accounts and structure only) | G2 | CMP-006 | partner |
| CMP-066 | Posting model gaps from the review | G2 | CMP-006 | partner |
| CMP-067 | KSA VAT return v2: corrections and amendment route, Boxes 10, 11, 14, 15, deductible percentage | G3 | CMP-010 | partner |
| CMP-068 | E-invoice content, retention and wording re-sourcing | G2 | CMP-003 | partner |
| LEG-026 | Live portal test by a registered taxpayer | G2 | - | eldon |
| LEG-027 | Native Saudi accountant: Arabic account names, SOCPA endorsement and effective date | G2 | - | eldon |

## 7. What this record does not do

- It flips no plan row to done (see the PR description for each row and its remaining gap).
- It does not change any design file, contract, chart or code. The closing line of [ksa-vat-return.md](ksa-vat-return.md) section 13 ("not reviewed by an accountant") stays as it is until CMP-010 design revision 9 updates it from this review. CMP-010 stays `doing`.
- It does not make any reviewer statement into confirmed law; the cites above stay the reviewer's until we read the Arabic texts ourselves.
