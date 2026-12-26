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

## Fix round 1 (coordinator 266): review of #1041
Author of this round: Claude Opus 5.5 (Claude Code). Goal of the brief, quoted: "no mail this PR says it covers
names the engine, the patch never touches a file a customer sent us, and the PR text says exactly what is still
open."
- M2: the patch touches only copies on an email record we sent, tied to no field; an untied copy is detached only
  when the mail job made it; anything else named like the invoice is left and named. Every File moved, detached or
  left is printed by id with its record (no file name, no address). L6: a fixed number of queries per 500 records.
- M1: our `welcome_email` hook (company, else the product name from `app_publisher`); `otp_issuer_name` set to the
  product name while empty or the engine's default "Frappe Framework" (the review said it had no default; it has),
  never over a person's name. Workflow, login-by-link, invitation, data-request and newsletter links stay open,
  listed with file and line in ADR-0147 and the PR text; no plan row opened (needs the partner's word).
- L1 ready prints refused first at send, for every row; L2 policy step 11 wording; L4 a busy database is raised
  again inside an Auto Repeat (the savepoint rollback can no longer hide it); L5 label reworded, pins recomputed;
  L7 the eight unbroken mutations now each fail a test (21 breaks, all caught).
- L3 not built: a stored message is quoted-printable MIME after the engine inlines its styles, and the unsubscribe
  words are translated; an exact strip cannot be shown safe without the real stored bytes. Named in the PR text.
- Found: CI python-tests fails at the round-0 head on three tests outside this PR's paths that pin the old hook
  lists (test_sec_004_live_helpers line 172, test_erp_013_live_adapter line 255, test_erp_013_uae_opening line 91).
- Eldon's review (REQUEST_CHANGES at 067fde62), same round: the three hook pins now list the new entries
  (coordinator's leave for those three files, lists only); Newsletter and Email Campaign rows refused at send
  (`mail_no_way_out`, notice), Email Digest open; the patch also leaves a File the mail itself sent (`fid`); L4
  narrowed to deadlock and lock wait; decision 9 names the `send_notification` rename limit; the PDF link claim
  corrected: shown only without the engine's stylesheet, UNVERIFIED with it (this corrects round 0's finding above).
- Bench, one run (erp025c266, down -v, image deleted): 27 ran, 25 OK; test_06 (SMTP: no test flag) and test_18
  (non-PDF bytes, before the patch ran) failed in their new setup, fixed, not re-run: the rewritten patch has not
  run on a real database; CI's real-bench job must pass them. 27 one-line breaks, all caught offline.
- Newsletter queues one row per reader: the refusal writes one notice per mailing. The newsletter
  subscription-confirm mail carries no reference and is not refused (open). 28 one-line breaks, all caught.
  Advisor calls this round: 3.
- Fix 2 (Low of the round 1 fix-check): a colleague's hand-attached file named like the print, on a mail whose queue
  row exists, moves with the copy; owner (whoever ran the send, a System Manager's "Send Now" included) and suffix
  (content hash, any upload) cannot tell them apart; docstring, ADR-0147, PR text say so; test F13 pins it. Opus 5.5.
- Eldon 22:43Z: 1 test_06 red in CI (test_04's System Settings save sets frappe.local.lang to the provisioned
  Arabic site, never put back): each test starts in English and restores it, test_06 checks both subjects exactly;
  local bench erp025c268 on an Arabic site: old file red as in CI, new 6/6 OK, down -v, image deleted. 2 the
  per-mailing notice looks for an existing notice (red without it). 3 ADR-0147 names the sender's own left copy.
