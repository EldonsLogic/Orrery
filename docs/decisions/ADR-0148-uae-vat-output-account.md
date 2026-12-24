# ADR-0148: The UAE VAT is read from one named, signed VAT output account (CMP-046 slice 3c)

Status: Proposed
Owner: partner
Approved by: pending. Eldon's line-by-line read (ADR-0031) and the security review (RULES 42) on PR #982. Eldon asked for this record in his review of #982 (2026-12-24, item 14).

Plan ID: CMP-046.

## Context
- [ADR-0142](ADR-0142-uae-tax-invoice-facts-on-the-invoice.md) point 3 (option C, Q-945) settled one reviewed UAE VAT rate file, `apps/engine/compliance/uae/vat_treatments.json`, named by the AE pack's `tax.taxCodesRef`. PR #982 adds a second signed file with a rule that applies to every UAE company: which tax row of an invoice is the VAT. RULES 42 says a compliance change needs an ADR, and none recorded this one.
- **The partner's answers.** Only the letters below are the partner's own words. The explanations follow what the partner's coordinator wrote in the linked comments.
  - **"Q: A"** (2026-12-24 13:38Z, [comment on #976](https://github.com/EldonsLogic/Orrery/pull/976#issuecomment-8034757989)). A UAE invoice may be entered in the books while the VAT rate file is unsigned. Only the print refuses.
  - **"R. A"** (13:38Z, same comment). The accountant names the VAT account before the rate file is signed, and the code reads the VAT from that account.
  - **"U: A"** (17:09Z, [comment on #982](https://github.com/EldonsLogic/Orrery/pull/982#issuecomment-8040589188)). Every UAE company's VAT account gets the approved number before the accountant signs the account file. No fallback to the first tax row is built.
  - **"V: B"** (17:09Z, same comment). Freight or fees entered as a tax row with an amount next to the VAT can be posted and do not print. Nothing refuses them on entry, and the UAE tax invoice document records this as a known limit.
- **Eldon's open questions.** These wait for Eldon, and this record does not claim his yes.
  - **"Q"**, on #976. May a UAE invoice be entered while the VAT rate file is unsigned? His options:
    - A) Yes, only the print refuses (the partner's answer, built).
    - B) No, not before the file is signed.
    - C) Yes, but the draft warns that the rate is not checked yet, and it ends with the signature.

    His side recommends C.
  - **"R"**, on #982. May a company name its own VAT account, with a start date? This is a different question from the partner's "R. A". His options:
    - A) No: one approved number for every UAE company, set on each company's account before the accountant signs (the partner's "U: A", built).
    - C) Before the files are signed, each company can name its own VAT account, confirmed by an accountant, with a start date; our number is the default for books we set up.

    His side recommends C.

  Neither question holds this merge. Both hold the signature.

## Decision
1. **The account rule.**
   - One file, `apps/engine/compliance/uae/vat_output_account.json`, names an account number, an account type and a root type, and nothing else. It is in force only when all of these hold: it is reviewed, it carries the accountant's sign-off (ADR-0031 condition 3), and its version and SHA-256 equal the pin in `print_formats/uae_vat_account.py`.
   - Today it is an unsigned draft. Its number `2210` is an UNVERIFIED proposal.
   - The account is found inside the invoice's own company: exactly one non-group account with that number, type and root type, read with system rights. It is never found by its name text.
   - The VAT row is the one tax row on that account. A line's rate is the value under that account's key in `item_tax_rate`, otherwise the VAT row's rate (`_get_tax_rate`, engine 15.129.2). Today a line's own `vat_rate` is still read first. Rows on other accounts (freight, fees) are not VAT.
   - Refused: no signed account file (`uae_vat_account_not_named`); the company's books lack that one account, or the read fails (`uae_vat_account_not_in_books`); tax but no row on the account (`uae_vat_row_missing`); two rows on it (`uae_vat_rows_several`).
   - An invoice with no rate above 0 on any tax row, line or `item_tax_rate` value needs no account.
2. **The four states of the two files.** This table describes what the code does today, for an invoice with a rate other than 0 on any tax row (a fee row included), line or `item_tax_rate` value. "Posts" means that the rate and account check does not refuse it; the fact checks of ADR-0142 point 1 still apply. The cells list only the rate and account codes; other print refusals can appear beside them.

   | Signed | Posting (`rate_refusals`) | Print (`_refusals`, dev and test) |
   |---|---|---|
   | Neither | posts, rate not checked | `uae_vat_account_not_named` |
   | Account file only | posts, rate not checked | `uae_standard_rate_unavailable` (among the other print checks) once the account and its row are found, otherwise that account or row code |
   | Rate file only | `uae_vat_account_not_named` | `uae_vat_account_not_named` |
   | Both | the account, the number of VAT rows and each line's rate are checked | the same, plus every print-only check (the line treatment, the VAT row's amount against the total tax, the totals, discounts, rounding, terms) |

   - Line rates that cannot be read are refused at print in every state, but at posting only once the rate file gives a usable rate.
   - Credit and debit notes skip the posting check, and the print refuses them.
   - While the release switch is closed (outside dev and test), an invoice print stops earlier with `uae_tax_invoice_not_released`.
   - `test_the_four_states_of_the_two_files_at_posting` covers the posting column. The print column is read from `uae_invoice_routing._refusals`.
3. **When "Q: A" ends.** By the partner's decision, it ends when the VAT rate file is signed.
   - The code today is wider. Posting stays open whenever `standard_rate` gives no rate or the AE pack cannot be read. That covers a signed file that is missing, changed or unpinned, a rate that is not verified, a supply date with no rate in force, and a sign-off date later than the server's clock.
   - The code cannot tell a file that was never signed from one that was signed and then broke. This applies to the rate file only: with a usable rate file, a broken account file refuses.
   - Medium 1 below closes this.
4. **Why the pack does not name the account file.**
   - The pack schema's `tax` object takes no extra keys and has no slot for one account. `coaTemplate` names a whole chart of accounts, and this file is not a chart, so `coaTemplate` stays pending.
   - Adding a slot would change the pack schema for all four countries.
   - The code therefore reads the file from one fixed path and checks it against its pin, as it checks the rate file. This reason is this record's proposal.
5. **"U: A" in practice.** No code checks that every UAE company holds the number before the accountant signs. That is a manual step of the signing. Once both files are signed, a company that lacks the account cannot post or print an invoice that carries a VAT rate.

## Owed before either file is signed (next slice, Eldon's grades on #982)
- **Medium 1** (item 10, also #976 items 2 and 10). Once the rate file has been signed, posting must refuse when the rate cannot be used. "No rate in force" always refuses. Turn `test_no_rate_on_the_date_or_no_date_does_not_refuse_here` (`test_cmp_046_vat_rate_print.py:325`; Eldon cited it at line 196 on #976).
- **Medium 2** (item 5). Divide by 100 as the engine does (Eldon, `taxes_and_totals.py` 15.129.2). Accept a VAT line only when its number is a percentage, and drop `vat_rate`. Until then `0.05` counts as 5%.
- **Medium 3** (item 4). A start date for the named number, so that a later file naming another number does not stop older invoices from printing. It is tied to Eldon's "R".
- **Lows.** Eldon set "before the signature" for the Mediums only. The Lows are listed on the same terms as our side's commitment:
  - item 12: warn on a draft whose price includes VAT;
  - items 7 and 13: name the account number in the message, give its own words to a rate that cannot be read, and ignore the engine's "not applicable" mark on other accounts (also #976 item 7);
  - items 2, 6 and 16: four tests;
  - #975 item 5: four untested refusals of the rate file reader.

## Alternatives rejected
- The engine's UAE VAT Settings: one untyped list of accounts per company, matched by the VAT 201 report against both sales and purchase rows (`uae_vat_201.py`, 15.129.2).
- The first tax row that carries a rate (the reading before this slice): a fee or freight row would be read as VAT.
- Matching the account by its name: the name carries the company's abbreviation, and an owner may rename it.

## Consequences
- Both files ship to the engine together and signed. A signed rate file alone stops the posting of taxed UAE invoices.
- Under "V: B", invoices with freight or fees with an amount beside the VAT post and never print. Two more cases post and never print today: a VAT row with a blank rate, and a zero-rated line whose only `item_tax_rate` key is a freight account. "V: B" does not name these two.
- Not settled here: the law on which rate applies. "The rate valid on the date of supply decides" is UNVERIFIED and is on the lawyer's list in [uae-tax-invoice.md](../compliance/uae-tax-invoice.md).

## Supersedes
None. Adds to ADR-0142 point 3.
