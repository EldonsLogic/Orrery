# Session log: cmp-046-second-tax-row

Date: 2026-12-26
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (implementation sub-agent of the coordinator; advisor called)
Plan IDs: CMP-046

## Summary
On #1027 (head 11e42831): once both UAE VAT files are signed, a UAE invoice is refused when it is booked if, beside the VAT row, a row with an amount sits on another account of type Tax, or on an account whose type cannot be read (`uae_tax_row_on_other_tax_account`).

- Decided (quoted, nothing more claimed): the partner answered card 15 ("a second tax line on a UAE invoice") in chat on 2026-12-26, word for word "go on, proceed with the recommendations". The recommended option was A: refuse it when the invoice is booked, once the files are signed. The one honest case the card named is a company that charges excise tax as a percentage, which waits until an accountant says how excise is booked.
- Other honest invoices it stops (written in `docs/compliance/uae-tax-invoice.md`): a levy charged as a percentage on an account of type Tax (UNVERIFIED whether such levies are invoiced this way); a correction row with a percentage on an account of type Tax; any of these when the rate stands only in the item's tax template.
- Source of the finding: Eldon's side's second read of #1027 (High).

## Files touched
- `print_formats/uae_vat_account.py` (`other_tax_on_tax_account`, `OTHER_TAX`), `print_formats/uae_invoice_facts.py` (`rate_refusals`), `i18n/document_labels.json` (1 new label, Arabic unreviewed).
- Tests: `test_cmp_046_vat_rate_print.py` (+2 tests), `test_erp_030_label_catalogue.py` (hashes, count).
- `docs/compliance/uae-tax-invoice.md` (posting paragraph).

## Tests
- CMP-046 files: 229 OK (227 at the base). `test_erp_030_label_catalogue.py`: 12 OK, as at the base. Both new tests turn red when the check is taken out, and the unreadable-account case turns red when only type Tax is counted. No bench.

## Decisions
- None new; the partner's answer above. ADR-0148 not changed here.
- Text round (same day, later): ADR-0148 now records this refusal in its excise point and in the "V: B" consequence (Tax or unreadable account refused once both files are signed; a blank type still posts), and `docs/compliance/uae-tax-invoice.md` no longer says posting checks "nothing more" than the VAT; no code changed.
- Text round, second commit: the "V: B" consequence credits item 3 with typed amounts and card 15 with the other rows; `uae-tax-invoice.md` "Known limit" names card 15 and keeps only accounts of another or a blank type.
- Text round, after the code review: the four-states table names `uae_tax_row_on_other_tax_account` in its "Both" row.

## Tokens or cost
Unknown.

## Next step
- The same check on #1049 (merge) and on the own-account slice of #1059 (blank types counted, rows named, a draft sentence). Review by a different model.
