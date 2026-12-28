# Session log: cmp-046-draft-warning-fix2

Date: 2026-12-25
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (implementation sub-agent of coordinator 273; advisor called twice)
Plan IDs: CMP-046

## Summary
Fix round 2 (the last) of #1059, on top of 9b197f0a, answering Eldon's side's read at 7e85f61b. Goal as briefed: "no single failed read can let an amount through once the files are signed, and both draft warnings say the whole truth."

- Item 1 (Medium): each typed row's account type is now read once per check (`typed_rows`). One read gives both answers: Tax, or blank/unreadable. The codes and the row names in the posting message come from that one read. Before, the type was read twice, so a failure of only the first read left the row in neither group and the invoice posted. The advisor found a second fail-open: on an invoice with no rate, a failed read of the VAT account in `line_rates` also counted as "no account". It is now refused with `uae_vat_account_not_in_books`: at print once the account file is signed and a row has an amount, and at posting once the rate pin is signed as well.
- Item 2 (Low): the draft warnings load the label file only when there is something to say. A load or display failure never stops a save (`warn`). The late-invoice warning gets the same fix.
- Items 5 and 3 (Low): both rate warnings now end with "Check the rate first: a posted invoice cannot be changed." or "Check this row first: a posted invoice cannot be changed.", in English and Arabic, still `reviewed: false`. The label hashes were recomputed (two values; the key hash is unchanged).
- Proof: 70 invoices x 4 file states, plus a variant whose books lack the VAT account (350 cells, every read working). Posted or refused is the same at 9b197f0a and here in every cell. With both files signed and one failed database read at each position (349 cells at 9b197f0a, 308 here), 12 posted before, 5 of them invoices that are refused when every read works. None posts now.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/uae_vat_account.py`: `typed_rows`, `_find_company_account`, `warn`, `line_rates` (failed read refuses), and `typed_row_names(rows=...)`.
- `apps/engine/change_engine/change_engine/print_formats/uae_invoice_facts.py`: `rate_refusals(typed=...)` and `check_before_posting` use one classification; both warnings go through `warn` (492 lines).
- `apps/engine/change_engine/change_engine/i18n/document_labels.json`: two English and two Arabic sentences extended.
- Tests: `test_cmp_046_draft_warning.py` (3 new tests and one extended); `test_erp_030_label_catalogue.py` (2 hash values).
- `docs/decisions/ADR-0148-uae-vat-output-account.md` and `docs/compliance/uae-tax-invoice.md`: only the lines these points made untrue.
- Not compared: the print. On that failed account read the print now refuses too (fail closed); the comparisons drove posting only.

## Decisions
- None new. ADR-0148 stays Proposed. The warning for VAT typed by hand stays the coordinator's choice under the partner's delegation (2026-12-25), to be confirmed by the partner.
- Answered, not changed: the VAT account and the account file are read again in `typed_code`. That code runs only after a typed row has been found, and it always returns a refusal code, so a failure there changes only the wording. The Company and Address reads raise on failure, so nothing posts. A signed account file that cannot be read gives no account. An invoice with a rate is then refused (`uae_vat_account_not_named`). On an invoice with no rate, a typed row on the VAT account is still refused by the type check. What remains are rate-kind rows at rate 0, whose amount the engine computes as 0.
- Changed only when the label file is broken: the late-invoice warning at posting no longer stops a posting that passed every check. The refusal message itself still needs the labels, so it still fails closed.

## Tokens or cost
Unknown.

## Next step
CMP-046: fix-check of this round, then Eldon's ADR-0031 line-by-line read and the RULES 42 review of #1049 and #1059. The partner confirms the "VAT typed by hand" choice and option A for "R". Before a signature: item 9 (a second percentage row on a Tax account), debit notes, excise, and the account changed after posting.
