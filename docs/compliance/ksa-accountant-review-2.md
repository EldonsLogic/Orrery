# KSA accounting and VAT: accountant review 2 (record)

Status: Record of an outside review. UNVERIFIED: every statement attributed to the reviewer is the reviewer's, not confirmed law. Reviewer 2 cited no sources and commented on one item only; almost every answer is a bare OK. Nothing in this record is adopted: it changes no design file, contract, chart or code, and it resolves none of the differences with [accountant review 1](ksa-accountant-review-1.md).

Plan ID: LEG-027 (native Saudi accountant confirms what the review 1 reviewer could not). Related: Q-810 (adoption of review 1), Q-901 (which review governs where they differ), CMP-065 to CMP-068, LEG-026.

## 1. Provenance

Second external accountant review of the same 92-item question pack as review 1, answered on 2026-12-17. The reviewer is named nowhere in the repo and is called "reviewer 2" here.

- **Form.** A JSON answers file (per item: ID, section, pack items covered, question, our assumption, answer, comment; plus a sign-off block marked confirmed and dated 2026-12-17), held by Eldon outside the repo and never committed. Questions and assumptions are in English; the reviewer's form language is Arabic.
- **Credentials.** The repo holds no statement of the reviewer's qualification or country of practice. LEG-027 asks for a native Saudi accountant; this record cannot show that criterion is met (see section 5). The one comment (F21) speaks from Egypt and UAE practice and says "not sure about KSA", which is evidence against calling reviewer 2 a native Saudi accountant. LEG-027 is closed by Eldon's word, PR #773.
- **Question pack.** Not stored in the repo; IDs and assumptions match review 1 (same items, same groupings). Reviewer 2's X5 covers review 1's "X5 / H1", H2 covers "H2 / H3", and so on.
- **"Reviewer states"** is the reviewer's comment, if any. A bare OK is recorded as "no comment".

## 2. Counts

92 items: OK 47, Change 1 (F21), Not sure 1 (A10), Not answered 43 (A1, F18, X4, X5, H2, H4, H6, H7, H10, P1, P2, P4, P5, P7, P8 and all 28 option-style items Q1 to Q28). One comment in total (F21).

## 3. Per-ID record

Columns: **Ours** = our assumption in short (as in review 1). **Answer** = reviewer 2's answer. **Reviewer states** = the comment, or "no comment". **Product change** = none from this record; where review 1 proposed a change, that proposal stands as it was, pending Q-810 and Q-901.

### 3.1 Basics and posting model (section 2)

| ID | Ours | Answer | Reviewer states | Product change |
|---|---|---|---|---|
| A1 | Accrual only, SAR 2 decimals; cash basis refused | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| A3 | IFRS for SMEs as adopted in KSA; 2015 vs 2025 edition needs confirmation | OK | no comment | None (names no edition or SOCPA date; section 5). |
| A5 | Perpetual, moving average; delivery posts cost of sales | OK | no comment | Review 1 additions unchanged, pending Q-810. |
| A6 | Standard posting model; categories S, Z, E, O | OK | no comment | Review 1 additions unchanged, pending Q-810. |
| A9 | A person approves postings; issued invoices never edited or deleted | OK | no comment | None. |
| A10 | Half-up per category and rate; return only adds issued figures | **Not sure** | no comment | None (differs from review 1, section 4.2). |

### 3.2 Chart of accounts (section 3)

| ID | Ours | Answer | Reviewer states | Product change |
|---|---|---|---|---|
| C-STD1 | Standard asset accounts 1000 to 1230; Arabic names unreviewed | OK | no comment | None by this record; review 1 proposal stands (section 4.1). |
| C-STD2 | Standard liability, income, expense accounts; Arabic names unreviewed | OK | no comment | As C-STD1. |
| C-STOCK | 1140, 5110, 5120, 5130, 2120, 2130; Arabic names unreviewed | OK | no comment | Review 1 additions unchanged, pending Q-810. |
| C-VATIN | Input VAT accounts 1150 to 1153; Arabic names unreviewed | OK | no comment | Review 1 additions unchanged, pending Q-810. |
| C-VATOUT | 2210 carries S, Z and E; 2220 reverse charge; Arabic names unreviewed | OK | no comment | None. |
| C93 | 2230 settlement; refund due a current asset; Arabic name unreviewed | OK | no comment | None. |
| C-ADV | 2150 and 1170 not linked by default; Arabic names unreviewed | OK | no comment | None by this record; review 1 proposal stands (section 4.1). |
| C-OPEN | 1190 temporary opening; 2170 round-off; opening stock to 3100; Arabic names unreviewed | OK | no comment | As C-ADV. |
| C-RND | 5310, 5330, 5340; Arabic names unreviewed | OK | no comment | None. |
| C91 | Equity 3100 to 3300 suit all entity types; Arabic names unreviewed | OK | no comment | As C-ADV. |
| C95 | 58-line chart; no zakat, EOSB, GOSI, salary, withholding | OK | no comment | As C-ADV. |
| C96 | IFRS for SMEs as endorsed by SOCPA; chart supports it | OK | no comment | As C-ADV. |

### 3.3 VAT treatments (section 4)

| ID | Ours | Answer | Reviewer states | Product change |
|---|---|---|---|---|
| D1 | Standard sale Box 1 (2210); purchase Box 7 (1151) | OK | no comment | None. |
| D3 | Medicines zero-rated, Box 3 | OK | no comment | None. |
| D4 | Exports Box 4, incl. services | OK | no comment | None. |
| D5 | Other zero-rated reasons refused until mapped | OK | no comment | None. |
| D6 | Exempt Box 5; out-of-scope no box | OK | no comment | None by this record; review 1 proposal stands (section 4.1). |
| D8 | Import VAT at customs: 1152, Box 8 | OK | no comment | None. |
| D9 | Reverse charge: 2220 and 1153, Box 9, VAT 0.00 | OK | no comment | None. |
| D11 | Refuse partial or no deduction, bad debt, capital assets, free supplies, import VAT via return, late claims | OK | no comment | As D6. |

### 3.4 E-invoicing (section 5)

| ID | Ours | Answer | Reviewer states | Product change |
|---|---|---|---|---|
| E1 | Legal requirements and rollout; clearance versus reporting | OK | no comment | None. |
| E5 | Archive retained 6 years (placeholder) | OK | no comment | As D6. |
| E9 | Invoice contents and totals rules | OK | no comment | As D6. |
| E15 | Credit and debit notes; 15 days after end of month | OK | no comment | None. |
| E17 | Imports, reverse charge; blocked input VAT refused | OK | no comment | As D6. |
| E18 | Invoice-level discount as document allowance with category and rate | OK | no comment | None. |

### 3.5 VAT return (section 6)

| ID | Ours | Answer | Reviewer states | Product change |
|---|---|---|---|---|
| F1 | Boxes 1, 3, 4, 5, 6 as described | OK | no comment | None. |
| F2 | Box 2 uncalculated; refuse if any citizen sale | OK | no comment | None. |
| F7 | Boxes 7, 8, 9; Box 7 requires same-period supply | OK | no comment | As D6. |
| F10 | Boxes 10 to 13; 10 and 11 not calculated | OK | no comment | None. |
| F13 | Boxes 14 to 16 uncalculated; corrections refused | OK | no comment | Review 1 additions unchanged, pending Q-810. |
| F16 | Due date last day of next month; calendar month or quarter only | OK | no comment | As D6. |
| F17 | Purchase adjustment negatives reduce input VAT | OK | no comment | None; LEG-026 portal test still governs (section 4.2). |
| F18 | SAR 15,000 versus 5,000 | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| F19 | First or stub period filed like any other; refused for now | OK | no comment | As D6; two-part item (section 4.1). |
| F20 | Earlier-period purchase notes and late claims in Adjustment column; refused for now | OK | no comment | As D6; two-part item (section 4.1). |
| F21 | Exempt sales without e-invoice still go in Box 5; refused for now; what evidence | **Change** | "must be filed in Egypt - nothing goes without official records - this in Egypt we not sure about kSA - also UAE is a must have record for any invoice" | None (section 4.2). |
| F22 | Which consolidated Arabic text governs | OK | no comment | None (names no text or edition; section 5). |
| G2 | Sales note column and period rules (three cases) | OK | no comment | None. |
| G5 | Purchase notes and input timing; cross-period refused | OK | no comment | As D6. |
| W1 | Warn but show figures: VAT differs from half-up; late note | OK | no comment | None. |
| R1 | Refusal list (no figures shown) | OK | no comment | As D6. |

### 3.6 Worked examples and tests (sections 6 and 7)

| ID | Ours | Answer | Reviewer states | Product change |
|---|---|---|---|---|
| X1 | Box 1: 9,333.33; Adjustment -400.00; VAT 1,340.00 | OK | no comment | None. |
| X2 | Boxes 4, 5, 6 | OK | no comment | None. |
| X3 | Boxes 7, 8, 9 | OK | no comment | None. |
| X4 | Box 12: 10,000.00; VAT 1,200.00 | Not answered | no comment | None. |
| X5 | Box 13 = 140.00; due 2026-11-30 (covers H1) | Not answered | no comment | None. |
| H2 | Issued VAT 0.01 off: accept, warn, keep issued figure (covers H3) | Not answered | no comment | None; LEG-026 stands. |
| H4 | Mixed zero-rated invoice (covers H5) | Not answered | no comment | None. |
| H6 | Zero-rated private education to a citizen: refuse | Not answered | no comment | None. |
| H7 | Refuse purchase note on earlier purchase, late claim, import VAT via return (covers H8, H9) | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| H10 | Tiny-invoice rounding | Not answered | no comment | None. |
| P1 | Opening stock credited to 3100 Capital; sale; trial balance; discount (covers P3, P6, P9) | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| P2 | Delivery: Dr 5110 100, Cr 1140 100 | Not answered | no comment | None. |
| P4 | Sale with 15% VAT: 172.50 / 150.00 / 22.50 | Not answered | no comment | None. |
| P5 | Receipt then invoice via 2120 | Not answered | no comment | None. |
| P7 | Stock shortage Dr 5120 / Cr 1140 | Not answered | no comment | None. |
| P8 | Credit note cancels VAT sale (covers P10) | Not answered | no comment | None. |

### 3.7 Open questions Q1 to Q28 (section 8)

No option chosen on any of the 28 option-style items. Ours is our recommendation as in review 1.

| ID | Ours (recommendation) | Answer | Reviewer states | Product change |
|---|---|---|---|---|
| Q1 | Half away from zero for negatives | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q2 | IFRS for SMEs with this chart | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q3 | a: leave out zakat, EOSB, GOSI, salary, withholding | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q4 | One account 2210 | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q5 | 2230; refund a current asset | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q6 | a: leave advances unconnected | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q7 | No approval for the automatic entry from an approved delivery | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q8 | Zero difference in simulation | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q9 | a: owner alone signs | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q10 | Keep 10% threshold | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q11 | (no recommendation) | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q12 | a: customs-paid VAT only | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q13 | a: keep refusing partial or no deduction | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q14 | Post 2220 and 1153; net to zero | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q15 | a: refuse unmapped reasons | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q16 | Portal uses the same 16 boxes | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q17 | Portal computes VAT; Box 9 VAT 0.00 | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q18 | Adjustment as a negative number | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q19 | Halalas accepted | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q20 | Out-of-scope never reported | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q21 | c: refuse all corrections | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q22 | a: no period exceptions | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q23 | (no recommendation) | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q24 | Split mixed zero-rated invoice by reason | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q25 | 15 days after month end; warn when late | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q26 | Name governing text | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q27 | a: refuse late claims | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |
| Q28 | a: keep as is | Not answered | no comment | Review 1 answer unchanged, pending Q-810. |

## 4. Conflicts with review 1

Neither review is adopted by this record. The founders decide which governs (Q-901, alongside Q-810). Kind: **additions** means review 1 accepted our item but asked for more; **disagrees** means review 1 said our design is wrong.

### 4.1 Reviewer 2 OK, review 1 Change or Disagree (18 items)

| ID | Ours | Review 1 | Reviewer 2 | Kind |
|---|---|---|---|---|
| C-STD1 | Asset accounts 1000 to 1230; Arabic names unreviewed | Change: list acceptable; add petty cash, other receivables, employee advances, deposits, intangibles; Arabic fixes, e.g. 1220 "مجمع الاستهلاك" | OK, no comment | Additions, plus Arabic names (see note 1) |
| C-STD2 | Liability, income, expense accounts; Arabic names unreviewed | Change: add payroll, GOSI, EOSB, zakat, withholding, other payables and more; 5230 "مصروف الاستهلاك"; rename clearing accounts | OK, no comment | Additions, plus Arabic names |
| C-ADV | 2150 and 1170 unlinked | Change: link as defaults; an advance is a VAT tax point | OK, no comment | Disagrees |
| C-OPEN | Opening stock to 3100; 2170 a liability | Change: all opening balances via 1190, zero before go-live; 2170 not a liability | OK, no comment | Disagrees |
| C91 | One equity set for all entity types | Change: equity by entity type; reserves optional | OK, no comment | Disagrees |
| C95 | No zakat, EOSB, GOSI, salary, withholding accounts in v1 | Change: not acceptable for 10 to 100 staff; add as plain accounts | OK, no comment | Disagrees |
| C96 | Chart supports IFRS for SMEs | Change: framework right, chart lacks the C95 accounts | OK, no comment | Disagrees |
| D6 | Exempt Box 5; out-of-scope no box | Change: placements right; wording on real estate; report exempt sales without e-invoice | OK, no comment | Additions |
| D11 | Refuse blocked VAT, late claims and others | Change: support blocked VAT and late claims | OK, no comment | Disagrees |
| E5 | 6-year retention | Change: 10 years default, 15 for real estate, never auto-delete | OK, no comment | Disagrees |
| E9 | Invoice contents as listed | Change: mostly right; add address parts, buyer ID, supply date, type, UUID | OK, no comment | Additions |
| E17 | Blocked input VAT refused | Change: first two points right; post blocked VAT to cost | OK, no comment | Disagrees |
| F7 | Box 7 requires same-period supply | Change: remove the same-period condition (Art. 49(8)) | OK, no comment | Disagrees |
| F16 | Calendar month or quarter only | Change: due date right; periods from the ZATCA registration | OK, no comment | Disagrees |
| F19 | Stub period filed like any other; refused for now | Change: reading right; do not refuse | OK, no comment | Two-part (note 2) |
| F20 | Notes and late claims in Adjustment column; refused for now | Change: current return, but column rules differ; do not refuse | OK, no comment | Two-part (note 2) |
| G5 | Cross-period notes and late claims refused | Change: netting right; accept late claims with a flag | OK, no comment | Disagrees |
| R1 | Refuse and show no figures | Change: keep most refusals, change four; show the worksheet | OK, no comment | Disagrees |

Notes:
1. The current chart (`apps/engine/compliance/ksa/sa_trading_chart_of_accounts.json`) names 1220 "مجمع الإهلاك"; review 1 asked for "مجمع الاستهلاك". Reviewer 2's OK on C-STD1 would accept the current name, but only if the form showed the reviewer the current Arabic names; the pack is not in the repo, so this is not confirmed.
2. F19 and F20 each state a reading and then "we refuse it for now". Review 1 accepted the reading and asked us to stop refusing. A bare OK does not say which part it approves.

Not conflicts: H7 (review 1 Disagree) and P1 (review 1 Change) are Not answered by reviewer 2. The Q1 to Q28 option choices of review 1 (eight different from our recommendation) have no reviewer 2 answer.

### 4.2 Other differences

| ID | Review 1 | Reviewer 2 | Note |
|---|---|---|---|
| F17 | Not sure: sign confirmed for sales boxes only; purchase side may be the opposite; test on the live portal first | OK, no comment | A bare OK settles nothing; LEG-026 still governs before any code change. |
| F21 | OK: Box 5 with evidence (contract, receipt, bank proof, ledger entry); no ZATCA letter needed; stop refusing | Change: the comment quoted in 3.5 | The comment is about Egypt and the UAE and says the reviewer is not sure about KSA; it gives no KSA position. It may mean an official invoice record is required, the opposite of review 1, but that reading is ours (UNVERIFIED). |
| A10 | OK, with XML standard and guideline cites | Not sure, no comment | No reason given. |

## 5. What this confirms for LEG-027

LEG-027 has three items. On this record none is confirmed; each has at most a bare tick.

| LEG-027 item | Items that ask it | Reviewer 2 answer | Enough? |
|---|---|---|---|
| Arabic account names against SOCPA's text | C-STD1, C-STD2, C-STOCK, C-VATIN, C-VATOUT, C-ADV, C-OPEN, C-RND, C91 (assumption: "The Arabic names are unreviewed and need your confirmation"); C93 (2230 name "unreviewed") | OK on all ten, no comment | No. A bare tick, no SOCPA text cited, no name corrected, and it contradicts review 1's specific corrections (note 1). Missing: a per-name check against SOCPA's Arabic text, or a statement that the reviewer read it. |
| SOCPA endorsement and Saudi effective date of the 2025 edition | A3 (asks to confirm the 2015 to 2025 move); C96 ("as endorsed by SOCPA") | OK, no comment | No. Names no edition, no SOCPA document and no Saudi date. Missing: the SOCPA notice or the date, with its source. |
| Edition of the Arabic Implementing Regulations | F22 ("Please tell us which text you rely on"); Q26 (asks to name the text and version) | F22 OK, no comment; Q26 Not answered | No. An OK to an open question names no text. Missing: the edition (or amendment list) and where it was read. |

Also: 43 items are Not answered, including all of Q1 to Q28; A10 is Not sure; the only comment (F21) is about Egypt and the UAE and says the reviewer is unsure about KSA. The record holds nothing showing reviewer 2 is a native Saudi accountant, which LEG-027 requires; the F21 comment speaks from Egypt and UAE practice and says "not sure about KSA", which is evidence against calling reviewer 2 a native Saudi accountant. LEG-027 is closed by Eldon's word, PR #773.

## 6. What this record does not do

- It flips no plan row; LEG-027 stays `todo`, CMP-010 and CMP-065 to CMP-068 are unchanged.
- It changes no design file, contract, chart or code, and withdraws no review 1 proposal.
- It does not make any reviewer statement into confirmed law.
