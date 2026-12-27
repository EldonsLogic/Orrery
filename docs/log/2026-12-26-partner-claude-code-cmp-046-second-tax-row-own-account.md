# Session log: cmp-046-second-tax-row-own-account

Date: 2026-12-26
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (implementation sub-agent of the coordinator; advisor called)
Plan IDs: CMP-046

## Summary
On the own-account slice on top of #1059 (head fe4963af): merged the card 15 change of #1027 and #1049, then made it fit this slice.

- Decided (quoted, nothing more claimed): the partner answered card 15 ("a second tax line on a UAE invoice") in chat on 2026-12-26, word for word "go on, proceed with the recommendations". The recommended option was A: refuse it when the invoice is booked, once the files are signed. The one honest case the card named is a company that charges excise tax as a percentage, which waits until an accountant says how excise is booked.
- Other honest invoices it stops (in `docs/compliance/uae-tax-invoice.md`): a levy charged as a percentage on an account of type Tax (UNVERIFIED whether such levies are invoiced this way); a correction row with a percentage on an account of type Tax; any of these when the rate stands only in the item's tax template. On this slice also the same on an account whose type is blank.
- Merge: a wrong rate, the typed row's code and the second-row code are given side by side; a per-piece row is judged as typed here, so it gets its one typed code.
- Second commit: `tax_rows` reads each row's account type once and returns three lists (typed on Tax, typed on a blank or unreadable type, rows worked out from a rate beside the VAT row); the VAT row's own account is not read; blank and unreadable types count; the message names the rows from that same read, never the VAT row; while the rate pin is unsigned, a draft with two or more such rows is warned (`uae_tax_rows_other_tax_account_draft`, Arabic unreviewed). `other_tax_on_tax_account` (a second read) is gone. One expectation turned on purpose: a percentage on an account without a type beside the VAT row is now refused once signed.

## Files touched
- `print_formats/uae_vat_account.py` (`tax_rows`, `typed_rows`, `draft_rate_warning`, `OTHER_TAX_UNCHECKED`), `print_formats/uae_invoice_facts.py` (`rate_refusals`, `_rate_refusals`, `check_before_posting`), `i18n/document_labels.json` (1 label widened, 1 new).
- Tests: `test_cmp_046_draft_warning.py` (+7 tests, 1 turned), `test_cmp_046_vat_rate_print.py` (per-piece case), `test_erp_030_label_catalogue.py` (hashes).
- `docs/compliance/uae-tax-invoice.md`; the two earlier logs of today arrive by the merge.

## Tests
- CMP-046 files: 283 OK. `test_erp_030_label_catalogue.py`: 12 OK. Six changes each turn the new tests red when made (blank or unreadable type not counted, names from a second read, the VAT row read and listed, no second-row code, no draft sentence). No bench.

## Third commit: country pack versions and times take ASCII digits only
- `components/compliance/country_pack/loader.py` (`SEMVER_RE`) and `pack.schema.json` (`$defs.semver`, `$defs.timeOfDay`): `\d` becomes `[0-9]`, so a version or a time written with other digit scripts is refused; new `tests/test_ascii_digits.py`. Red without the code change: 5 subtests fail. The country pack folder: 320 OK (CI's `discover` picks the new file up).

## Fourth commit: the words after the advisor's check
- The Arabic draft sentence now says "if one of these rows is not the VAT" (it read "if none of these rows is"). Both new labels add the way out for an account without a type, in the words of `uae_tax_row_account_type_blank`: set the type in the chart of accounts, or ask whoever keeps it. `uae-tax-invoice.md` names one more honest case: freight or a fee charged as a percentage on an account without a type (the engine's UAE chart has "Shipping & Handling" without one).
- Old against new, fe4963af against this head: 2688 synthetic invoices (7 row kinds x 6 accounts x amount 0 or not x VAT row at 5, 15, 0 % or none x rate on the row or only on the line x 4 file states), plus one failed read at each position with both files signed. Nothing refused before posts; unsigned identical; 36 newly refused, each with `uae_tax_row_on_other_tax_account`; no failed-read run posts. The same run for #1027 (32 newly refused) and #1049 (32) against their starts: nothing loosened.

## Decisions
- None new. ADR-0148 not changed here.
- Text round (same day, later): the #1049 text round merged in; ADR-0148 gains point 6 (card 15, checked against this head's code), its lines on an untyped percentage, a rate-0 share row, the changeover checklist, excise and "V: B" follow it, and the open item on the second percentage row is removed; `uae-tax-invoice.md` "Known limit" names card 15; no code changed. Second merge: #1027 and #1049 wording of "Known limit" and "V: B" not taken, this branch's own kept.
- Text round, after the code review: ADR-0148 names the card 15 code and draft warning in the four-states table and the fourth invoice-line refusal; point 6 and `uae-tax-invoice.md` say that blank types go beyond the card's words and wait for the partner's own yes before the merge; the doc names the draft gap of a 0 % VAT row with no amount beside one other row (review F3).

## Tokens or cost
Unknown.

## Next step
- Review by a different model of the three branches. ADR-0148's open item on the second percentage row is now stale and needs its own edit.

## Words round on #1059 (coordinator 302, Claude Opus 5.5)
- The partner, in chat, 2026-12-26 14:11:33Z, word for word: "A for all as recommended" (a list of cards, A recommended on each). The card on accounts without a type: once the UAE tax files are signed, a second percentage on an account with no type set is refused too, freight as a percentage on "Shipping & Handling" included, until someone sets the type ([comment on #1059](https://github.com/EldonsLogic/Orrery/pull/1059#issuecomment-8095032820)). Eldon has not answered this card; it is no founder read.
- ADR-0148 (Proposed on main and here, so edited in place) and the comments in `uae_vat_account.py` and `uae_invoice_facts.py` name this answer for blank types; a type that cannot be read stays refused by our own fail-closed choice.
- `uae_tax_row_on_other_tax_account` and `uae_tax_rows_other_tax_account_draft` take the F4 words of the rules-stamp branch byte for byte; `uae_tax_row_account_type_blank` adds that with a type other than Tax the invoice posts but usually cannot print. Arabic unreviewed (ADR-0033). The AE `evidence.json` lists the fourth "invoice line" code. Catalogue hashes renewed; the key hash is unchanged. No rule, code path or outcome changes.
