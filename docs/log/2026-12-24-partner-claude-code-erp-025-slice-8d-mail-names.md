# Session log: erp-025-slice-8d-mail-names

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder; coordinator 260)
Plan IDs: ERP-025

## Summary
ERP-025 slice 8d: outgoing mail no longer names the engine (header, footer, read pixel, unsubscribe link of mail
about one document, "view in browser" key link), a ready-made print of any DocType is refused, an Auto Repeat never
mails a tax invoice, old stored invoice copies leave the email record, and the Low of our #1025 review is closed.

## Files touched
- apps/engine/change_engine/change_engine/outgoing_mail.py: new; engine names out of mail, settings kept neutral
  (footer, view link, account unsubscribe and tracking, print as PDF), ready prints of any DocType, Auto Repeat
  override for Sales Invoice (its import guarded: a moved Auto Repeat never stops mail).
- apps/engine/change_engine/change_engine/queued_invoice_email.py: `attachments_list` always refuses an invoice
  print read by another mail context; every row made neutral at send; ready prints refused at queue and send;
  `write_notice` split from `notify_refusal` (no commit for Auto Repeat).
- apps/engine/change_engine/change_engine/hooks.py: mail entries only (after_install, after_migrate,
  make_email_body_message, Auto Repeat class, System Settings, Email Account and Print Settings validate).
- apps/engine/change_engine/change_engine/patches/erp_025_move_stored_invoice_copies.py, patches.txt: open path 1.
- apps/engine/change_engine/change_engine/i18n/document_labels.json: `mail_ready_print` (Arabic not reviewed);
  tests/test_erp_030_label_catalogue.py pins renewed (123 labels; the old pins equal the set without the new one).
- tests: test_erp_025_outgoing_mail.py (new, 13), test_erp_025_outgoing_mail_real_bench.py (new, 5, collected
  through the queued mail bench module), the queued mail offline stubs (Auto Repeat module); queued mail bench:
  test_01b pins `get_html_and_style` and Auto Repeat's two methods, tests 04 and 13 use the engine's own reader for
  their controls, new test_18 (the patch on real copies), test_19 (a real invoice Auto Repeat), test_20 (PDF).
- docs/decisions/ADR-0147: decision 7 narrowed, decisions 8 and 9, Eldon's answer on the card recorded (Status
  stays Proposed; his agreement with the ADR as a whole is open). docs/architecture/engine-version-policy.md step 11.
- .github/workflows/tests.yml: the new test files named.

## Decisions
- No new ADR: ADR-0147 (Proposed) extended. Founder answers used, not widened: both founders "keep refusing" mail no
  person sent; automatic mail is a later design (ERP-050 proposed by Eldon), not built here.

## Tokens or cost
Unknown.

## Findings
- Every print-view PDF keeps a hidden "Get PDF" link to the engine's download method (frappe www/printview.html
  line 21): an engine name in every mailed or printed PDF (ADR-0016). Not fixed here (outside the slice's paths).
- A site-config mail account is named "Frappe" unless `email_sender_name` is set: provisioning must set it.
- Auto Repeat of invoices is off on a fresh site (Customize Form switch).

## Next step
ERP-025: the PDF link above; prints of other DocTypes made from parameters and caller-rendered files (payment
request, workflow action) still go out as the mail job; mass-mail unsubscribe needs a gateway route; stock and
custom invoice layouts.
