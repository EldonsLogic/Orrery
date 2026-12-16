# Session log: erp-017-branded-emails

Date: 2026-12-16
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation sub-agent; advisor consulted twice)
Plan IDs: ERP-017

## Summary
ERP-017 slice 1: one locked, tenant-branded invoice-notice email (subject, HTML part, plain-text part) in Arabic or English, built on the ERP-016 branding guardrails. It renders only; nothing sends.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/branded_emails.py` (new): `render_invoice_notice_email(language, params, branding)` returns `RenderedEmail` (template id, version, sha256 of the language's canonical source, subject, html, text).
- `apps/engine/change_engine/change_engine/tests/test_erp_017_branded_emails.py` (new): 15 tests, written first.
- `docs/PLAN.md`: ERP-017 `todo` to `doing` (owner partner).

## What the template guarantees
- Six labelled slots (customer name, invoice number, issue and due dates, amount, currency), all untrusted text. Missing, unknown, non-text, blank, over-long or malformed values are refused, and so is any C0, DEL, C1, U+2028/2029, bidi embedding, override, isolate or mark (LRM, RLM, ALM). Escaping cannot neutralise these characters, so they are refused, not stripped. Free text is HTML-escaped and isolated in `<bdi>`; numbers, IDs and dates sit in `<bdi dir="ltr">`. Amounts are passed in, never computed.
- Slot values never reach the subject (fixed copy plus the tenant display name from branding) and there are no links. This follows `contracts/connector-email.md` section 8; the template is not wired to it.
- Branding goes through `resolve_document_branding` (ERP-016): a primary colour that fails contrast is darkened or refused. Every colour and font in the output is a token value or the checked primary, and the module source has no colour or font literal (tested). Styles are inline because email clients drop `<style>`. The email is light theme only (`color-scheme: light`); no dark email tokens exist yet.
- Arabic: `lang="ar" dir="rtl"` on `<html>` and on the content wrapper (some clients drop `html` attributes). The Arabic copy is UNREVIEWED (ADR-0033), so Arabic renders only when `CHANGE_ENGINE_ENV` is dev or test.
- No engine name in any part (ADR-0016). A rendered part that contains one is refused, so a customer whose name contains an engine name is refused too (fails closed, rare false positive).
- Formatted slots take ASCII digits only. The engine-name scan runs before the logo is inserted, because base64 can spell a name by chance.
- Each language has one canonical source holding all of its copy and its markup fragments (`<bdi>` wrappers, the logo tag). `TEMPLATE_HASHES` pins it and a golden-hash test forces a deliberate `TEMPLATE_VERSION` bump on any copy edit. The marker is also in `data-template` on `<html>`.

## Decisions
- The email copy lives in `branded_emails.py`, not an i18n catalogue. The print formats keep labels in Python dicts, and ERP-030 (doing) moves them to the catalogue. Keeping the email copy inside the source also keeps it under the template hash.
- No "Powered by" footer in slice 1. The shared label is gated as a whole, so it would refuse English in production too, and it would sit outside the hash.

## Tests
- `PYTHONPATH=apps/engine/change_engine:. python3 -m unittest apps/engine/change_engine/change_engine/tests/test_erp_017_branded_emails.py`: 15 tests, OK.
- Mutation check, run in a scratch copy outside the repo: 18 mutations, all caught. Each one removed a guard or changed the copy: escaping, the control and bidi refusal, the missing-slot check, the unknown-slot check, the format check, the real-date check, the length cap, the Arabic gate, the engine-name check, the display-name check, a copy edit (golden hash), markup in `<title>`, a token colour, the `<bdi>` around the customer name, and the contrast-checked primary, `re.ASCII` on the digit patterns, a changed `<bdi>` fragment (caught by the golden hash), and scanning the logo's base64 for engine names.
- Found and fixed during the session:
  - `<title>` carried `<bdi>` markup, which clients show as literal text.
  - `\d` accepted non-ASCII digits.
  - The `<bdi>` and logo markup sat outside the hash.
  - The editor had written literal bidi characters into the source, which are now `\u` escapes.

  Each fix has a test, apart from the escapes, which a grep confirmed.
- Proposed review tier: 3 (security: untrusted text into outbound HTML). The founders may downgrade it to 2.

## Left for later slices
- Other templates: quote, payment receipt, reminder.
- Sending through the email connector once ADR-0081 is accepted. It will need the logo as a CID attachment, because Gmail and others block `data:` and SVG images in email.
- Optional "Powered by" footer and dark-mode email tokens.
- Native Arabic review of the email copy (ADR-0033).
- Wiring the new test into `.github/workflows/tests.yml`, a path outside this task. CI's unmapped-test guard refuses the PR until the test is listed there.

## Tokens or cost
Not measured.

## Next step
Wire the test into CI and give the PR a cross-model review. Then ERP-017 slice 2.
