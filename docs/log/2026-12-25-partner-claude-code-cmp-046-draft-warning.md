# Session log: cmp-046-draft-warning

Date: 2026-12-25
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (implementation sub-agent of coordinator 270; advisor called twice)
Plan IDs: CMP-046

## Summary
Built the partner's answers "EE: A", "GG: A" and "OO: A" (2026-12-24 22:47Z, recorded in the [comment on #1027](https://github.com/EldonsLogic/Orrery/pull/1027#issuecomment-8048724022)), stacked on #1049 (head ac8bb3e0, unchanged). Goal as briefed: "the three answers of the partner are in the code, the tests and the documents, and nothing that posts today with the unsigned files is refused."

- EE: while the VAT rate pin says unsigned, a UAE draft that carries a rate (or a value that cannot be read) gets one warning, `uae_vat_rate_not_checked_draft` (English and Arabic, Arabic unreviewed). It is part of the same message as the existing draft warning when both apply, never stops a save, is not shown on the save that posts, and ends when the pin says signed.
- OO: once the rate pin says signed, a tax amount typed by hand on an account whose type is blank or cannot be read is refused with `uae_tax_row_account_type_blank` ("set the type of the account", the row named as on #1049, no account number). Unreadable accounts move from `uae_vat_row_not_percentage` / `uae_tax_row_typed_beside_vat` to this code and are still refused. Accounts of another type still post. With the unsigned files nothing changes.
- GG: checked only. The VAT-row kinds had tests except "On Previous Row Amount", which is now added (red when that kind is let through).
- Point F (fix-check N1 on #1049): a description that the 300-character cut leaves as only the start of the row's own "<number> - " is named "#n". A test now pins the size of the cut, and the docstring names exactly which marks are dropped and which are kept.
- Comparison of ac8bb3e0 with this tree: 60 synthetic invoices x 4 file states, 240 cells. Print outcomes are identical everywhere. Posting changes only for typed amounts on blank-type accounts in "rate file only" and "both". Codes change, refused both before and after, for unreadable accounts. The draft warning appears only in "neither" and "account only", on the invoices that carry a rate.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_vat_account.py`: `UNTYPED`, `RATE_UNCHECKED`, `typed_on_untyped_account`, `rate_unchecked`; the typed rows split by account type; N1; docstrings.
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: one draft message; `rate_refusals` appends the new code once signed; the posting message names the rows; docstrings (497 lines).
- `apps/engine/change_engine/change_engine/i18n/document_labels.json`: two labels.
- Tests: new `test_cmp_046_draft_warning.py` (14 tests); `test_cmp_046_vat_rate_print.py` (turned expectations, "On Previous Row Amount"); `test_erp_030_label_catalogue.py` (recomputed hashes); `.github/workflows/tests.yml` (one file name added to the CMP-046 line).
- `docs/decisions/ADR-0148-uae-vat-output-account.md`, `docs/compliance/uae-tax-invoice.md`, AE `evidence.json` (the release-condition sentence only).

## Decisions
- None new. The partner's answers are applied as written, and ADR-0148 records them. Eldon's "R" (a company's own VAT account) stays open, with the coordinator's choice under the partner's delegation (option A, Eldon's C), and nothing is built on it.
- Choices made within the brief: the warning follows the rate pin, not the rate for a date, so it ends on a draft with no date of supply. With a signed pin but an unusable rate there is no warning, because posting refuses that invoice. An invoice whose only tax is a typed amount with no rate is not warned, because the print refuses it for another reason.

## Tokens or cost
Unknown.

## Next step
- CMP-046: the coordinator commits and opens the PR stacked on #1049; a cross-model review. A bench run shows the engine's own dialog for the warning and the refusal.
- Waits: Eldon's "R" (the partner), the delivery sentence (the accountant), which type "Shipping & Handling" gets (the accountant, UNVERIFIED), debit notes, excise, the account changed after posting.

## Fix round 1 on #1059 (same day; Claude Opus 5.5, implementation sub-agent of coordinator 272; advisor called twice)
Goal as briefed: "a draft that the print will refuse says so in true words, every message gives a way out that works, and Eldon's Lows of #1049 are closed."

- Review M1: a draft whose VAT is only typed by hand (no rate; a typed amount on an account of type Tax, or of a blank or unreadable type; a total tax other than 0) gets `uae_vat_typed_not_printable_draft` while the rate pin says unsigned. This is the coordinator's choice under the partner's delegation (2026-12-25), to be confirmed by the partner. It replaces the choice above ("not warned"). One draft gets at most one rate warning (`uae_vat_account.draft_rate_warning`). Typed rows that cancel out to 0 print on a zero-rated invoice, so they are not warned; Chargeable and Expense Account rows are not warned either ("V: B").
- L1: "This does not stop you posting it". L2: the account-type words add "check that the account exists in this company" and "or correct the row"; "Sales Tax Payable -> Tax" is marked UNVERIFIED for the accountant. L3: not changed, because an uncut "2300" on account 2300 would then show the account number. L4 (a hidden direction mark before the number a person typed still shows that number) is known and disclosed; not changed.
- Eldon's side's read of #1049: item 1, `uae_vat_row_missing` when the found VAT account has no row (5 tests now expect that reason, as he counted); item 1, a wrong rate and a typed row give both reasons; item 4, a test that only a number is dropped (the cut size was already pinned; both proven by mutation); item 6, the engine refuses a negative line at posting (read in the 15.129.2 source), so the typed-row words no longer name a rounding difference; item 9, one line in ADR-0148's open list, no rule change; items 10 and 11 were already closed at 7e85f61b.
- Comparison of 7e85f61b with this tree: 70 synthetic invoices x 4 file states x (account read works, account read fails), 560 cells. Posted or refused: identical in all 560. Reason codes change in 7 (items 1). The draft text changes in the two unsigned states only.
- Tests (pydantic 2 venv): CMP-046 files 67 + 88 + 116 OK; erp_016, erp_037, erp_017 319 OK; erp_007, erp_025, erp_030 net-total 182 OK; erp_013 UAE opening 8 passed; country pack 120 OK. check_docs, scan_secrets, hygiene and engine imports pass. Not run: a bench.
