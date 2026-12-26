# Session log: erp-025-queued-invoice-email

Date: 2026-12-24
Author: partner
Tool and model: claude-code (Claude Opus 5.5, builder for coordinator 244/245; fixer for coordinator 249)
Plan IDs: ERP-025

## Summary
Slice 8b: a queued email renders its Sales Invoice print with the rights of the user who queued it, never as the mail job's Administrator, and a real bench run proves slices 8a and 8b for restricted users.

## Files touched
- apps/engine/change_engine/change_engine/queued_invoice_email.py (moved out of print_formats in round 1): new `SenderRightsEmailQueue` (engine Email Queue subclass). At send it checks that the row's owner may read the invoice (any print format), makes the print's HTML as the owner and hands it to the engine's own attachment code; it refuses a sender who is Administrator, Guest, missing or disabled; a refusal ends the row as `Error` with the code and sends nothing. At queue time a person sending from a request is refused at once; a job or an automated message is refused at send.
- apps/engine/change_engine/change_engine/hooks.py: one line, `override_doctype_class["Email Queue"]`.
- apps/engine/change_engine/change_engine/tests/test_erp_025_queued_invoice_email.py: 18 offline tests.
- apps/engine/change_engine/change_engine/tests/test_erp_025_queued_invoice_email_real_bench.py: 11 bench tests (print view, PDF, form email at once and queued, job, notification, bulk, lost right, disabled, deleted, no person, stored copy, a stock format, same bytes as before).
- .github/workflows/tests.yml: the offline file in the ERP-016/017 step, the bench file in the live-only list.

## Decisions
- The engine's print view wraps a template error in its own print error (`pdf_body_html`): refusals are found along the exception's chain of causes.
- A row with no person behind it (Administrator) is refused: no recorded rule lets it carry a customer document (founder question in the result).
- No ADR: same pattern as slice 6 and 8a (engine hooks, no contract change). Superseded in round 1: the review found an authorisation rule here, recorded in ADR-0147.

## Bench findings (own stack erp025b-c244, removed at the end)
- Stock ERPNext gives role All read on level 1 of the Sales Invoice: level 1 hides nothing there; the test uses level 2.
- wkhtmltopdf fails on any missing asset and the headless engine serves none: engine-made PDFs of Jinja prints fail on this bench for every user; the test serves empty assets.
- The full CI module list plus this class took 308 s on a fresh site; the runner's limit for that call is 300 s and the job headroom allows at most 390 s.
- Payment Request (erpnext) renders its print eagerly as the submitting user, so slice 8a covers it; Delivery Trip, Request for Quotation and Salary Slip mail other documents.
- `store_attached_pdf_document` is on on a fresh site; with it on, a mail sent at once by a user without write on the email record fails in upstream code.

## Round 1 fixes (coordinator 249, review of #970 and points 1 to 3 of Eldon's review of #965)
- H1: the whole attachment, PDF step included, is made by the engine's own `attach_print` as the sender, through a mail context subclass; `send` mirrors upstream lines 188-212 and the bench pins upstream's source of `send`, `SendMailContext.attachments` and `_store_file`. A Sales Invoice print that arrives ready-made (`print_html`) is refused, not cleaned: the engine's own mail form never sends one.
- M1: language, both template environments and the print flag are put back on every way out. M2: `bilingual_tax_invoice.py` (#965's file, changed on this branch only) raises a lost or busy database or a time limit again; other engine errors stay a refusal, as #965's tests pin. M3: a refusal writes an Alert Notification Log (owner, or System Managers), catalogue text and code only. M4: the stored invoice copy sits on the queue row. M5: ADR-0147.
- L1 to L6: Guest and re-raise tests; an upstream check, loud in tests and a log line in production; five catalogue rows (Arabic not reviewed, hashes renewed); the module imports no print module at load.
- #965 points: `uae_invoice_routing._supply_date` re-raises a hidden supply date; tests for the UAE-only fields and read-only field levels.
- Correction to the review: role All reads only its own email records (`if_owner`), so the stored copy on the email record was open to Inbox Users who read the invoice, not to every reader.
- Bench (own stack erp025c249, ERP-025 class only, removed after): run 1, 15 tests, 14 OK; test_10's second-reader witness was wrong (it assumed role All reads others' email records). Fixed, and test_10 extended to sending at once with stored copies on; run 2 on the same image: 15 OK in 132 s. Stack, volumes, networks and image removed.
- The INDEX.md row for ADR-0147 is written by hand: no script generates that file.

## Tokens or cost
Unknown.

## Next step
Coordinator: commit, merge main and #965's new head (the catalogue hash pins change on merge), then round 2 review (Tier 3, RULES 42) and the founder card on mail that no person sent.
