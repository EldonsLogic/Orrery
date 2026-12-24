# Session log: erp-025-queued-mail-2

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder, coordinator 256)
Plan IDs: ERP-025

## Summary
ERP-025 slice 8c, stacked on PR #970: every point of Eldon's "Taken in the next slice" table on #970 is closed,
each with a test that fails without the change, so a later product route may send an invoice this way.

## Files touched
- `apps/engine/change_engine/change_engine/queued_invoice_email.py` (the brief named its old place under
  `print_formats/`; the module moved in #970):
  - M1: the queue-time check renders with `frappe.www.printview.get_html_and_style` (same template, no access
    log line, no commit), the format resolved from the attachment or the invoice default, never the request;
    a missing template is refused.
  - L3: invoice mail is refused (`invoice_mail_engine_changed`) while `upstream_gaps()` is not empty, in
    `send` before the mail context, when queueing, and in `attachments_list` (read by upstream's own mail
    context, so a renamed upstream `send` is covered); other mail goes on.
  - c251 N3: a short fault when queueing reaches the sender as itself, without the print error text.
  - c251 N4: the stored-copy docstring names the File owner.
- `tests/test_erp_025_queued_invoice_email.py`: M1, M2 (test mode off, stand-in mail server, two people, one
  served), L1 (six short faults), L3, L5 (stored copy on retry, no PDF at queueing), N3.
- `tests/test_erp_025_queued_invoice_email_real_bench.py`: test_15 (M1 with test mode off, control first),
  test_16 (sender limited to another company), test_17 (invoice cancelled after queueing).
- `i18n/document_labels.json`: one label for the new refusal; pins in `tests/test_erp_030_label_catalogue.py`
  recomputed (118 labels; the old pins equal the 117 without it).
- `docs/decisions/ADR-0147-*.md` (Proposed): Eldon's six sentences, decision 7 for L3, "Approved by" kept
  honest.

## Decisions
- ADR-0147 decisions 5 to 7 added (Proposed). No founder answer invented.

## Corrections to earlier logs
- The #970 fix-round log says 18 offline and 11 bench tests; at #970's head they were 24 and 15 (c251 N4).
  This slice: 38 offline and 18 bench tests in the ERP-025 queued mail files; 29 one-line breaks, all caught.
- Two bench runs: the first (18 OK) was before the review found the renamed-`send` gap in L3; the second ran
  on the final code.

## Tokens or cost
Unknown.

## Next step
- ERP-025: the engine marks in every mail (header `X-Frappe-Site`, footer "Sent via ..."), before any mail
  reaches a customer (ADR-0016); needs `hooks.py` and site setup, outside this slice.
- ERP-025: our own refusal notice with the first product route that mails an invoice (ADR-0147).
