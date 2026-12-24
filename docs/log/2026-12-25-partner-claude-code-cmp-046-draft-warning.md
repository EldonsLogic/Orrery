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
