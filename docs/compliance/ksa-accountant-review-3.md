# KSA accounting and VAT: accountant review 3 (record)

Status: Record of an outside review. UNVERIFIED: every statement attributed to the reviewer is the reviewer's, not confirmed law, and was not checked against ZATCA or SOCPA texts. Nothing in this record is adopted: it changes no design file, contract, chart or code, and it resolves none of the differences between reviews.

Plan ID: LEG-027. Related: Q-810 (adoption of [review 1](ksa-accountant-review-1.md)), Q-901 (which review governs where they differ; [review 2](ksa-accountant-review-2.md)).

## 1. Provenance

Third external accountant review of the same 92-item question pack, submitted 2026-12-17 with a sign-off marked confirmed and dated 2026-12-11. The reviewer is named nowhere in the repo and is called "reviewer 3" here.

- **Form.** A JSON answers file (per item: ID, pack items covered, question, our assumption, answer, comment; plus a sign-off block), held outside the repo and never committed. Comments are in English.
- **Credentials.** The reviewer's qualification and country are not on file. This record cannot show that reviewer 3 is a native Saudi accountant.
- **Missing content.** On C-STD1 and C-STD2 the reviewer says the Arabic changes will be given by phone; on C-STOCK the changes; on C93 and C-RND "will discuss". None of that is on file.

## 2. Counts

92 items: Change 41, Not answered 34, OK 12, Agree 3, Disagree 2.

- **OK (12):** C-VATIN, C-VATOUT, C-ADV, C-OPEN, C91, D11, F17, X1, X2, X3, X4, X5.
- **Agree (3):** H2, H4, H10.
- **Not answered (34):** P1, P2, P4, P5, P7, P8 and Q1 to Q28.
- **Disagree (2):** H6, H7 (section 3).

## 3. Change and Disagree items

"Rewording" marks an item where the reviewer restates our assumption with no change of rule that we can see (our reading).

| ID | What reviewer 3 changes |
|---|---|
| A1 | Cash basis is allowed with ZATCA approval up to SAR 5,000,000 of taxable supplies; convert foreign currency at the rate on the tax due date. |
| A3 | States SOCPA adopted the 2025 (third) edition, for periods from 2027-01-01, early use allowed. No SOCPA document named. |
| A5 | Rewording (stock count differences reach profit or loss through an adjustment account). |
| A6 | Rewording (out of scope is tagged internally and not reported; a credit note carries the original invoice reference). |
| A9 | Rewording (debit note for increases, note linked to the original). |
| A10 | Keeps half-up; says the standard does not address negatives (see Q1); adds manual review of a differing document, corrected by note. |
| C-STD1 | Replaces the account list with statement of financial position lines, including intangibles, right-of-use assets and other investments. |
| C-STD2 | Same for liabilities and equity: adds loans, lease liabilities, zakat provision, long-term Murabaha or Ijara, end-of-service benefits, statutory reserve. Says nothing on income or expense accounts. |
| C-STOCK | Changes wanted, not stated. |
| C93 | "Will discuss"; no content. |
| C-RND | "Will discuss"; no content. |
| C95 | Leaving out zakat, end-of-service, GOSI, salary and withholding accounts fits only a company with no staff, zakat or non-resident payments; a typical one needs them. |
| C96 | Framework right; those accounts are essential for a company with staff and zakat and must be added before the chart supports the reporting. |
| D1 | Rewording (account numbers are our own designation). |
| D3 | Rewording. |
| D4 | Puts exports in **Box 3**, not Box 4. Conflicts with reviewer 3's own F1 and OK on X2, and with review 1. |
| D5 | Map all other zero-rated reasons to Box 3 and stop refusing, including private education and healthcare to citizens. Conflicts with reviewer 3's own H6 (Box 2). |
| D6 | Rewording. |
| D8 | Rewording. |
| D9 | Rewording (account numbers are our own choice). |
| E1 | Simplified invoices are reported within 24 hours; standard invoices are cleared in real time. |
| E5 | Six years is a statutory minimum, not a placeholder; 11 years for movable and 15 for immovable capital assets. |
| E9 | A standard invoice needs the buyer's VAT number, or another ID if the buyer is not registered. |
| E15 | A late note may be flagged or rejected by Fatoora, not only warned about. |
| E17 | Non-deductible input VAT goes to expense or cost; refusing it is our design choice. |
| E18 | Rewording (category and rate sit in `cac:TaxCategory` under `cac:AllowanceCharge`). |
| F1 | Box 3 takes all domestic zero-rated sales, not only medicines. |
| F2 | Box 2 supplies must be reported; our refusal is a system gap. |
| F7 | Rewording (Box 8 is goods; Box 9 typically services). Keeps the same-period condition for Box 7. |
| F10 | Box 12 is the sum of Boxes 7 to 11. |
| F13 | Rewording (Box 16 depends on Boxes 13, 14 and 15). |
| F16 | Monthly is mandatory above SAR 40 million; ZATCA may approve or require another period. |
| F18 | SAR 15,000, tested on the net tax difference of one return (review 1 says no netting). |
| F19 | A first or stub period is filed like any other (due last day of next month, no pro-rating); questions why we refuse it. |
| F20 | Confirms the five-year limit and the adjustment column. |
| F21 | Exempt sales without an e-invoice go in Box 5, backed by retained evidence; no note on the return. |
| F22 | Relies on ZATCA's latest Arabic PDF plus Gazette amendments, notably April 2025; no official consolidated text. |
| G2 | Rewording (the filed-return evidence rule is ours, not statutory). |
| G5 | Earlier-period purchase notes go in the Adjustment column and late claims (five years) are accepted; refuse neither. |
| W1 | A late note may carry penalties and is not simply a warning. |
| R1 | The refusals are system limits; ZATCA rules permit or require most of these cases. |
| H6 (Disagree) | Accept, and report private education to a citizen in Box 2. |
| H7 (Disagree) | Accept all three: earlier-purchase note in the Adjustment column, late claim, and import VAT through the return with ZATCA approval (cites Art. 42; review 1 cites Art. 44 and agreed to keep refusing this one). |

## 4. Where reviews 1 and 2 differ (Q-901)

The 21 items Q-901 lists, by the side reviewer 3 takes (our reading). Reviewer 3 is not adopted.

- **With review 1:** C95, C96, E17, F16, F19, F20, F21, G5, R1.
- **Partly with review 1:** C-STD1 and C-STD2 (more accounts; no Arabic names on file), E5 (longer for capital assets, but keeps 6 years and no 10-year default), E9 (buyer ID only).
- **With review 2 (bare OK):** C-ADV, C-OPEN, C91, D11 (the OK on D11 conflicts with E17, G5, H7 and R1), F17.
- **Neither:** D6 (rewording only), F7 (keeps the same-period condition review 1 removes, against its own G5 and H7).
- **A10:** keeps the half-up rule (as review 1) but marks Change.

## 5. LEG-027

This record confirms none of the open points on the reviewer's authority: A3 names no SOCPA document or mandatory-date source, no Arabic account name is checked, and qualification and country are not on file. F22 and F21 give a reading on the Regulations text and on Box 5 that agrees in substance with review 1. LEG-027 stays as closed by Eldon.
