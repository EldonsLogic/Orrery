# Session log: erp-025-queued-invoice-email

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Claude Opus 5.5, builder for coordinator 244/245)
Plan IDs: ERP-025

## Summary
Slice 8b: a queued email renders its Sales Invoice print with the rights of the user who queued it, never as the mail job's Administrator, and a real bench run proves slices 8a and 8b for restricted users.

## Files touched
- apps/engine/change_engine/change_engine/print_formats/queued_invoice_email.py: new `SenderRightsEmailQueue` (engine Email Queue subclass). At send it checks that the row's owner may read the invoice (any print format), makes the print's HTML as the owner and hands it to the engine's own attachment code; it refuses a sender who is Administrator, Guest, missing or disabled; a refusal ends the row as `Error` with the code and sends nothing. At queue time a person sending from a request is refused at once; a job or an automated message is refused at send.
- apps/engine/change_engine/change_engine/hooks.py: one line, `override_doctype_class["Email Queue"]`.
- apps/engine/change_engine/change_engine/tests/test_erp_025_queued_invoice_email.py: 18 offline tests.
- apps/engine/change_engine/change_engine/tests/test_erp_025_queued_invoice_email_real_bench.py: 11 bench tests (print view, PDF, form email at once and queued, job, notification, bulk, lost right, disabled, deleted, no person, stored copy, a stock format, same bytes as before).
- .github/workflows/tests.yml: the offline file in the ERP-016/017 step, the bench file in the live-only list.

## Decisions
- The engine's print view wraps a template error in its own print error (`pdf_body_html`): refusals are found along the exception's chain of causes.
- A row with no person behind it (Administrator) is refused: no recorded rule lets it carry a customer document (founder question in the result).
- No ADR: same pattern as slice 6 and 8a (engine hooks, no contract change).

## Bench findings (own stack erp025b-c244, removed at the end)
- Stock ERPNext gives role All read on level 1 of the Sales Invoice: level 1 hides nothing there; the test uses level 2.
- wkhtmltopdf fails on any missing asset and the headless engine serves none: engine-made PDFs of Jinja prints fail on this bench for every user; the test serves empty assets.
- The full CI module list plus this class took 308 s on a fresh site; the runner's limit for that call is 300 s and the job headroom allows at most 390 s.
- Payment Request (erpnext) renders its print eagerly as the submitting user, so slice 8a covers it; Delivery Trip, Request for Quotation and Salary Slip mail other documents.
- `store_attached_pdf_document` is on on a fresh site; with it on, a mail sent at once by a user without write on the email record fails in upstream code.

## Tokens or cost
Unknown.

## Next step
Coordinator: the one-line pin in test_sec_004_live_helpers.py, the bench module line and the test time limit in run_real_bench_ci.py (owners), catalogue text for the new codes, then review (Tier 3, RULES 42).
