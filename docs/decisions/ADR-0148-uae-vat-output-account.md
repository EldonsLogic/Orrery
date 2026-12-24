# ADR-0148: The UAE VAT is read from one named, signed VAT output account (CMP-046 slice 3c)

Status: Proposed
Owner: partner
Approved by: pending. Eldon's line-by-line read (ADR-0031) and the security review (RULES 42) on PR #982 and on PR #1027, which updates this record. Eldon asked for this record in his review of #982 (2026-12-24, item 14).

Plan ID: CMP-046.

Updated by CMP-046 slice 3d (Eldon's Medium 1 and 2 and the Lows of #982; fix-check L1 to L4), and by fix round 1 on #1027 (the items of Eldon's side's read of #1027: 1, 3, 6 to 9, 14, 15, 17, 19). This update needs its own review on #1027. Updated again on 2026-12-25 by the CMP-046 fee-words slice (rows "3, 5", 7 and 14 to 17 of Eldon's side's read of #1027, stacked on #1027): a message of its own for a typed row beside a right VAT row, one sentence for a fee without VAT, and the chart sentence in point 1 corrected. Fix round 1 on #1049 (same day): the "invoice line" sentences add that the line then has its own VAT treatment and to ask the company's accountant, and are listed as open for the accountant; no tax treatment is decided.

## Context
- [ADR-0142](ADR-0142-uae-tax-invoice-facts-on-the-invoice.md) point 3 (option C, Q-945) settled one reviewed UAE VAT rate file, `apps/engine/compliance/uae/vat_treatments.json`, named by the AE pack's `tax.taxCodesRef`. PR #982 adds a second signed file with a rule that applies to every UAE company: which tax row of an invoice is the VAT. RULES 42 says a compliance change needs an ADR, and none recorded this one.
- **The partner's answers.** Only the letters below are the partner's own words. The explanations follow what the partner's coordinator wrote in the linked comments.
  - **"Q: A"** (2026-12-24 13:38Z, [comment on #976](https://github.com/EldonsLogic/Orrery/pull/976#issuecomment-8034757989)). A UAE invoice may be entered in the books while the VAT rate file is unsigned. Only the print refuses.
  - **"R. A"** (13:38Z, same comment). The accountant names the VAT account before the rate file is signed, and the code reads the VAT from that account.
  - **"U: A"** (17:09Z, [comment on #982](https://github.com/EldonsLogic/Orrery/pull/982#issuecomment-8040589188)). Every UAE company's VAT account gets the approved number before the accountant signs the account file. No fallback to the first tax row is built.
  - **"V: B"** (17:09Z, same comment). Freight or fees entered as a tax row with an amount next to the VAT can be posted and do not print. Nothing refuses them on entry, and the UAE tax invoice document records this as a known limit.
- **Eldon's questions.** Eldon's side answered them, and the delivery question of the review of #1027, on 2026-12-24 ([comment on #1027](https://github.com/EldonsLogic/Orrery/pull/1027#issuecomment-8045077827)): **Eldon's side recommends C, C and refuse (2026-12-24, on a general word, Eldon can still change it); the partner's answer is pending.** "Q: C" and "R: C" are not built. The delivery refusal is already built by slice 3d (a VAT row "On Previous Row Total" is refused once both files are signed, Consequences below), so a "no" from the partner means taking it out; only its message sentence (item 5) is not built.
  - **"Q"**, on #976. May a UAE invoice be entered while the VAT rate file is unsigned? His options:
    - A) Yes, only the print refuses (the partner's answer, built).
    - B) No, not before the file is signed.
    - C) Yes, but the draft warns that the rate is not checked yet, and it ends with the signature.

    His side recommends C (2026-12-24).
  - **"R"**, on #982. May a company name its own VAT account, with a start date? This is a different question from the partner's "R. A". His options:
    - A) No: one approved number for every UAE company, set on each company's account before the accountant signs (the partner's "U: A", built).
    - C) Before the files are signed, each company can name its own VAT account, confirmed by an accountant, with a start date; our number is the default for books we set up.

    His side recommends C (2026-12-24).
  - **Delivery.** VAT on goods plus delivery (a VAT row "On Previous Row Total"). His side recommends: refuse it at posting once the files are signed (built in slice 3d), with a message that says to enter delivery as an invoice line (item 5 of the review of #1027, not built, waits for the partner's answer). Freight is a fee, so the fee sentences of point 1 ("enter the fee as an invoice line") touch this open point; they decide nothing on delivery.

  None of the three holds this merge. All three hold the signature.

## Decision
1. **The account rule.**
   - One file, `apps/engine/compliance/uae/vat_output_account.json`, names an account number, an account type and a root type, and nothing else. It is in force only when all of these hold: it is reviewed, it carries the accountant's sign-off (ADR-0031 condition 3), its version and SHA-256 equal the pin in `print_formats/uae_vat_account.py`, and that pin says signed. Each of the two pins carries a "signed" value (`False` today); a test keeps it equal to its file's status, so the PR that signs a file must flip it.
   - Today it is an unsigned draft. Its number `2210` is an UNVERIFIED proposal.
   - The account is found inside the invoice's own company: exactly one non-group account with that number, type and root type, read with system rights. It is never found by its name text.
   - The VAT row is the one tax row on that account, and it must be of type "On Net Total": only there does the engine read its number as a percentage of the line's net amount (`taxes_and_totals.py` lines 719-725, 15.129.2; "On Item Quantity" is an amount per piece, line 734). A line's rate is the value under that account's key in `item_tax_rate`, otherwise the VAT row's rate (`_get_tax_rate`, lines 510-517). Every number is divided by 100, as the engine does. The engine's "N/A" under another account is no rate; under the VAT account's key it is refused when the invoice carries a rate other than 0 somewhere (an invoice whose only values are "N/A" and 0 needs no account, point 1 below). A line field `vat_rate` is not read: the engine does not install it. The engine's UAE set-up adds a read-only `tax_rate` to a line, filled from the item's tax rows (`regional/united_arab_emirates/utils.py` lines 43-55, 15.129.2); it is not read. Rows on other accounts (freight, fees) are not VAT.
   - Refused: no signed account file (`uae_vat_account_not_named`); the company's books lack that one account, or the read fails (`uae_vat_account_not_in_books`); tax but no row on the account (`uae_vat_row_missing`); two rows on it (`uae_vat_rows_several`); a VAT row of another type, or a row on the account with an amount and no rate (`uae_vat_row_not_percentage`); a rate that cannot be read (`uae_vat_rate_unreadable`). The four account messages add the number the signed file names. `uae_vat_row_missing` and `uae_vat_account_not_in_books` also say "If no VAT is due, enter the fee as an invoice line. That line then has its own VAT treatment: ask the company's accountant about it." (row 7 of the read of #1027; the rule is unchanged; open for the accountant, below).
   - **A tax amount typed by hand** (a row of type "Actual", or of a blank or unknown type, with an amount) on an account of type Tax, or on an account whose type cannot be read in the invoice's company, is refused at posting once the rate pin says signed (`uae_vat_row_not_percentage`, Eldon's item 3 on #1027). It does not matter whether the account file is signed or the books hold its number, and it applies also beside a correct VAT row. Beside a right VAT row (one row on the named account, of type "On Net Total", 0 % included) the code is `uae_tax_row_typed_beside_vat`: its words name the row by its description, as plain text and without an account number, and say to enter a fee or a rounding difference as an invoice line, whose VAT treatment the company asks its accountant about, or, if it is neither, to ask whoever keeps the chart of accounts (rows "3, 5" of the read of #1027; review M1 and L4 on #1049); which invoices post does not change. Rows on accounts of another type still post ("V: B"); the engine's standard chart gives freight the type "Chargeable" (`standard_chart_of_accounts.py`, "Freight and Forwarding Charges", 15.129.2). Corrected 2026-12-25: its UAE chart template does have a freight account, "Shipping & Handling", and a "Sales Tax Payable" account, both without a type (`ae_uae_chart_template_standard.json` lines 376 and 381, 15.129.2); this record said before that it had no freight account. The engine's own UAE set-up makes its "VAT 5%" account with the type Tax (`setup/setup_wizard/operations/taxes_setup.py` line 235, 15.129.2), so a typed amount on it is refused. **Known limit:** a typed amount on an account whose type is blank is not refused, because freight and fee accounts may have no type and refusing them would break "V: B" (tested). The engine's UAE template account "Sales Tax Payable" is such an account, so VAT typed on it posts; treating a blank type as unreadable waits for the partner.
   - An invoice with no rate other than 0 on any tax row or `item_tax_rate` value needs no account (a negative rate counts as a rate and is refused).
2. **The four states of the two files.** This table describes what the code does today, for an invoice with a rate other than 0 on any tax row (a fee row included) or `item_tax_rate` value. "Signed" means the pin says signed and the file matches it. "Posts" means that the rate and account check does not refuse it; the fact checks of ADR-0142 point 1 still apply. The cells list only the rate and account codes; other print refusals can appear beside them.

   | Signed | Posting (`rate_refusals`) | Print (`_refusals`, dev and test) |
   |---|---|---|
   | Neither | posts, rate not checked | `uae_vat_account_not_named` |
   | Account file only | posts, rate not checked | with a normally taxed VAT row, `uae_standard_rate_unavailable` (among the other print checks) once the account and its row are found, otherwise that account or row code; with the VAT row at 0 and only a fee row taxed, no rate code but `uae_vat_treatment_not_stated` and `uae_invoice_details_disagree` |
   | Rate file only | `uae_vat_account_not_named` | `uae_vat_account_not_named` |
   | Both | the account, the VAT row and each line's rate are checked; a rate that cannot be used refuses; a typed amount on an account of type Tax refuses (`uae_tax_row_typed_beside_vat` beside a right VAT row) | the same, plus every print-only check (the line treatment, the VAT row's amount against the total tax, the totals, discounts, rounding, terms) |

   - Line rates that cannot be read are refused at print in every state; at posting once the rate file gives a usable rate, or once its pin says signed.
   - No rate in force on the date of supply refuses at posting (`uae_standard_rate_not_in_force`) once the rate pin says signed: a reviewed file whose pin says unsigned gives no rate at all (Eldon's item 1 on #1027), so only a signed pin can say so.
   - Credit and debit notes skip the posting check, and the print refuses them.
   - While the release switch is closed (outside dev and test), an invoice print stops earlier with `uae_tax_invoice_not_released`.
   - `test_the_four_states_of_the_two_files_at_posting` covers the posting column. The print column is read from `uae_invoice_routing._refusals`.
3. **When "Q: A" ends.** By the partner's decision, it ends when the VAT rate file is signed, and the code now follows it (Eldon's Medium 1 on #982).
   - The rate pin says whether the pinned file is signed. Once it does, posting refuses an invoice that carries a VAT rate whenever the rate cannot be used: a file missing, changed or unpinned, a rate not verified, a sign-off date later than the server's clock, the AE pack unreadable or naming another file (`uae_standard_rate_unavailable`). Each case is tested.
   - So the code tells a file that was never signed (open, "Q: A") from one that was signed and then broke (refused). An invoice with no VAT rate still posts. VAT typed as an amount is refused the same way, by its account's type Tax, also when the account file fails too (missing, or a server clock behind both sign-offs) or the books lack its number (Eldon's item 3 on #1027; the known limit recorded here before is closed).
   - The account pin's "signed" value changes no posting outcome on its own: with the rate pin unsigned posting stays open ("Q: A"), and with it signed a missing account file already refuses. It makes a reviewed account file whose pin still says unsigned name no account.
4. **Why the pack does not name the account file.**
   - The pack schema's `tax` object takes no extra keys and has no slot for one account. `coaTemplate` names a whole chart of accounts, and this file is not a chart, so `coaTemplate` stays pending.
   - Adding a slot would change the pack schema for all four countries.
   - The code therefore reads the file from one fixed path and checks it against its pin, as it checks the rate file. This reason is this record's proposal.
5. **"U: A" in practice.** No code checks that every UAE company holds the number before the accountant signs. That is a manual step of the signing. Once both files are signed, a company that lacks the account cannot post or print an invoice that carries a VAT rate, and the message names the number to look for.

## Before either file is signed (Eldon's grades on #982)
- **Done in slice 3d:** Medium 1 (item 10, #976 items 2 and 10; the test is turned and renamed `test_no_rate_on_the_date_always_refuses_and_no_date_is_left_to_the_facts`), Medium 2 (item 5), and the Lows: item 12 (the draft warns for a price with VAT inside), items 7 and 13 (#976 item 7; at posting and in the router; the installed print in fix round 1 on #1027, below), items 2, 6 and 16, #975 item 5.
- **Still owed: Medium 3** (item 4). A start date for the named number, so that a later file naming another number does not stop older invoices from printing. It waits for Eldon's "R", as does a company's own VAT account.
- **Done in fix round 1 on #1027 (our L1):** the shared print adapter (`bilingual_tax_invoice.py`, `_refuse_unreadable_uae_rates`) now answers an unreadable rate with `uae_vat_rate_unreadable` too, so the installed print, the router and posting use the same words.
- **Done in fix round 1 on #1027:** item 3 (a typed amount on an account of type Tax), item 1 (a pin that says unsigned gives no rate), item 9 (the draft warning reads the tick box as the engine does and never stops a save), tests for items 7, 8 and 17, and the wording items.
- **Open, waits for the partner:** Eldon's side's answers to "Q" (C), "R" (C) and delivery (refuse), above; "Q" and "R" are not built, the delivery refusal is (slice 3d). Item 5 (one sentence in the message on delivery) waits for the same answer; the fee sentences of point 1 already touch it, since freight is a fee (review M1 on #1049).
- **Open for the accountant** (review M1 on #1049): the "enter it as an invoice line" sentences of `uae_vat_account_not_in_books`, `uae_vat_row_missing` and `uae_tax_row_typed_beside_vat`. Whether a pass-through fee, a rounding difference and freight belong on an invoice line, and with which VAT treatment, is not decided; the words send the company to its accountant ([uae-tax-invoice.md](../compliance/uae-tax-invoice.md), "Open for the accountant").
- **Open, to settle before a signature** (from the read of #1027, "Outside this PR", already on `main`):
  - A debit note (`is_debit_note` ticked) skips the whole posting check and can post at 15 % with both files signed. Whether the engine limits who may tick that box was not checked.
  - The engine lets a user with the right change the account of a tax row after posting (`account_head` allows changes on a posted invoice, `sales_invoice.py` lines 870-887); the check runs only at posting.
  - Excise: goods with excise tax and VAT taken on price plus excise ("On Previous Row Total") are refused once signed, and an invoice line cannot replace an excise row. With VAT "On Net Total" they post on the price without excise and never print. Excise typed as an amount on an account of type Tax is now refused too (item 3), also beside a correct VAT row; an excise row as a percentage is not affected. The lawyer should say on which amount the VAT is due (UNVERIFIED here).

## Alternatives rejected
- The engine's UAE VAT Settings: one untyped list of accounts per company, matched by the VAT 201 report against both sales and purchase rows (`uae_vat_201.py`, 15.129.2).
- The first tax row that carries a rate (the reading before this slice): a fee or freight row would be read as VAT.
- Matching the account by its name: the name carries the company's abbreviation, and an owner may rename it.

## Consequences
- Both files ship to the engine together and signed. A signed rate file alone stops the posting of taxed UAE invoices.
- The "signed" value ships in the app code, the files do not. Once the rate pin says signed, every site where the rate file is missing (today the dev bench mounts neither file) refuses every UAE invoice that carries a VAT rate (`uae_standard_rate_unavailable`). Shipping the files is part of the signing.
- Under "V: B", invoices with freight or fees with an amount beside the VAT post and never print. Two more cases post and never print today: a VAT row with a blank rate and no rate under the VAT account's key in any line's `item_tax_rate` (with such a key it posts and prints), and a zero-rated line whose only `item_tax_rate` key is a freight account. "V: B" does not name these two.
- VAT entered as a share of another row ("On Previous Row Total", for example VAT on the net amount plus freight) is now refused at posting once both files are signed. It is near "V: B", which names freight rows beside the VAT, not the VAT row's own type. Eldon's side recommends this refusal (2026-12-24, on a general word, Eldon can still change it); the partner's answer is pending.
- Not settled here: the law on which rate applies. "The rate valid on the date of supply decides" is UNVERIFIED and is on the lawyer's list in [uae-tax-invoice.md](../compliance/uae-tax-invoice.md).

## Supersedes
None. Adds to ADR-0142 point 3.
