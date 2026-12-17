# Session log: erp-017-branded-emails

Date: 2026-12-16
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation sub-agent; advisor consulted twice). Round-1 fixes: Claude Opus 5.5 (implementation sub-agent; advisor consulted twice). Round-1 review: Claude Fable 5.2. Round-2 fixes: Claude Opus 5.5 (implementation sub-agent; advisor consulted twice).
Plan IDs: ERP-017

## Summary
ERP-017 slice 1: one locked, tenant-branded invoice-notice email (subject, HTML part, plain-text part) in Arabic or English, built on the ERP-016 branding guardrails. It renders only; nothing sends.

## Builder brief
Reconstructed from the PR body and the builder's result; the brief itself was not saved.
- Build ERP-017 slice 1: one locked invoice-notice email, Arabic and English, rendered only. No sending and no connector wiring, because ADR-0081 (email connector) is Proposed. `contracts/` and `connectors/` stay untouched.
- Follow `contracts/connector-email.md` section 8:
  - One pinned template hash per language.
  - Untrusted slot values only in the body, refused or escaped (fail closed).
  - No links. Amounts are passed in, never computed.
- Use ERP-016's branding guardrails (contrast-checked primary, sanitised logo, display name). Colours and fonts come from tokens only (ADR-0014). No engine name in any part (ADR-0016). Arabic copy is unreviewed, so it is dev and test only (ADR-0033).
- Tests first, then a mutation check. Stay inside the task's paths: the new module, a new test file, the ERP-017 PLAN row and this log. No git writes. About 400 changed lines.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/branded_emails.py` (new): `render_invoice_notice_email(language, params, branding)` returns `RenderedEmail` (template id, version, `sha256:<hex>` of the language's canonical source, subject, html, text).
- `apps/engine/change_engine/change_engine/tests/test_erp_017_branded_emails.py` (new): 32 tests after fix round 2, written first.
- `apps/engine/change_engine/change_engine/i18n/email_invoice_notice.json` (new, fix round 2): the email copy, Arabic and English, with a `reviewed` flag per string.
- `apps/engine/change_engine/change_engine/i18n/email_copy.py` (new, fix round 2): the small loader that checks a catalogue and fails closed.
- `.github/workflows/tests.yml`: the coordinator added the new test file to the ERP-016 unittest step (CI's unmapped-test guard needs it).
- `docs/PLAN.md`: ERP-017 `todo` to `doing` (owner partner).

## What the template guarantees
- **Six labelled slots**, all untrusted text: customer name, invoice number, issue and due dates, amount, currency.
  - Missing, unknown, non-text, blank, over-long or malformed values are refused.
  - **Hidden characters are refused by Unicode category:** control, format (zero-width, bidi, tag), surrogate, private use, unassigned, and line and paragraph separators. So are the blank fillers (Hangul and braille blanks), combining grapheme joiners and variation selectors.
  - **Kept:** ZWNJ and ZWJ, in the customer name and the display name only. The opening importer accepts them in names too.
  - **No links:** the customer name and invoice number may not hold a link shape: a listed scheme followed by text (`http`, `https`, `ftp`, `file`, `mailto`, `javascript`, `vbscript`, `data`), `//` (so any `scheme://`), `www.`, an email address, or an IPv4 address. A bare web address such as `noon.com` is allowed (partner decision 4 B, fix round 2). They are checked on a normalised copy, so full-width letters, ideographic dots, joiners and combining marks do not hide one.
  - **Escaping:** values are HTML-escaped. Free text sits in `<bdi>`; numbers, IDs and dates sit in `<bdi dir="ltr">`.
  - **Arabic plain text:** every value is wrapped in FSI and PDI (U+2068, U+2069). Checked with FriBidi 1.0.13: `2026-0042` no longer shows as `0042-2026`.
  - Amounts are passed in, never computed.
- **Subject and links:** slot values never reach the subject, which is fixed copy plus the tenant display name from branding. The email has no links. This follows `contracts/connector-email.md` section 8; the template is not wired to it.
- **Display name:** the same character rules apply to it.
- **Branding:** `resolve_document_branding` (ERP-016) is used, so a primary colour that fails contrast is darkened or refused.
  - Every colour and font in the output is a token value or the checked primary. The module source has no colour or font literal (tested).
  - Styles are inline because email clients drop `<style>`.
  - Light theme only (`color-scheme: light`).
  - The details table is a data table with row headers (`scope="row"`).
- **Arabic:** `lang="ar" dir="rtl"` is set on `<html>` and on the content wrapper. The Arabic copy is UNREVIEWED (ADR-0033), so Arabic renders only when `CHANGE_ENGINE_ENV` is dev or test.
- **No engine name (ADR-0016):** no part may name the engine, and neither may an SVG logo's markup or text.
  - The scan runs on a detection copy: compatibility forms are folded, and format characters, combining marks and blanks are removed.
  - So `ERP` plus ZWNJ plus `Next`, a full-width `ERPNext` and `Frap` plus a combining mark plus `pe` are refused.
  - A customer name that contains an engine name is refused too (fail closed; see the open questions).
  - The scan runs before a PNG or JPEG logo is inserted, because base64 can spell a name by chance.
- **Pinned source:** each language has one canonical source holding all of its copy, its markup and how each value is wrapped (`<bdi>`, FSI and PDI, `$amount $currency`, the logo tag).
  - `TEMPLATE_HASHES` pins it as `sha256:<hex>`, the contract's format.
  - The golden hashes are keyed by (version, language) and are append-only, so a copy edit needs a deliberate `TEMPLATE_VERSION` bump.
  - The marker is also in `data-template` on `<html>`.

## Decisions
- **Email copy (corrected in fix round 2):** the copy lives in `i18n/email_invoice_notice.json`, in this PR (partner decision 3 A). The template hash still pins it, because the hashed source is built from the catalogue. Round 1 had wrongly said ERP-030 would move it; ERP-030 covers only the ERP-007 and ERP-016 document labels.
- **No "Powered by" footer in slice 1.** The shared label is gated as a whole, so it would refuse English in production too, and it would sit outside the hash.
- **Template version stays 1** after the round-1 fixes; the golden hashes were re-pinned. Version 1 was never merged, so no old revision exists to keep.

## Tests
- `PYTHONPATH=apps/engine/change_engine:. python3 -m unittest apps/engine/change_engine/change_engine/tests/test_erp_017_branded_emails.py`: 28 tests, OK.
- **Mutation check before round 1:** 18 of 18 caught. Each mutation removed a guard or changed the copy:
  - slot checks: escaping, the control and bidi refusal, the missing-slot check, the unknown-slot check, the format check, the real-date check, the length cap
  - gates and checks: the Arabic gate, the engine-name check, the display-name check
  - pinned source: a copy edit (golden hash), markup in `<title>`, `re.ASCII` on the digit patterns, a changed `<bdi>` fragment (golden hash)
  - branding: a token colour, the `<bdi>` around the customer name, the contrast-checked primary, scanning the logo's base64 for engine names
- **Mutation check after round 1:** 44 of 44 caught.
  - The review's survivors are now caught: the title escape, the brand-name escape, the display-name check, each part dropped from the engine scan, and the logo escape.
  - So is one mutation for each round-1 guard.
- **Found and fixed during the session:**
  - `<title>` carried `<bdi>` markup, which clients show as literal text.
  - `\d` accepted non-ASCII digits.
  - The `<bdi>` and logo markup sat outside the hash.
  - The editor wrote literal bidi characters into the sources, twice. A test now refuses literal invisible characters in both files.
- **Proposed review tier:** 3 (security: untrusted text into outbound HTML). The founders may downgrade it to 2.

## Review round 1 (Claude Fable 5.2: PASS, 0 Blocker or High, 5 Medium, 7 Low)
- **Fixed with tests:**
  - M1: links in free text.
  - M2: hidden characters, and the engine name hidden by them.
  - M3: Arabic plain-text order.
  - M4: display-name guards. The review's six surviving mutations are now caught.
  - L1: version-keyed golden hashes.
  - L2: wrappers moved into the hashed source.
  - L3: `sha256:` prefix.
  - L5: SVG logo text.
  - L6: table semantics.
  - L7: this log.
- **Open questions to the partner (lane founder), from the result of the fix task:**
  - M1: bare host names. They are refused for now. False positives include title prefixes written without a space (`عيادة د.أحمد`, `م.خالد`, `Dr.Ahmed Clinic`), `Acme Co.Ltd` and `INV:2026`.
  - M5: which row moves the email copy to a catalogue.
  - L4: names with LRM, RLM or ALM (the importer accepts them), and names that contain an engine word, such as "Frappe House Cafe" or "Frappé". Both are refused for now.

## Left for later slices
- Other templates: quote, payment receipt, reminder.
- Sending through the email connector once ADR-0081 is accepted. It will need the logo as a CID attachment, because Gmail and others block `data:` and SVG images in email (UNVERIFIED).
- Optional "Powered by" footer and dark-mode email tokens.
- Native Arabic review of the email copy (ADR-0033).

## Tokens or cost
Not measured.

## Next step
The round-1 questions (M1, M5, L4) were answered on 2026-12-16; see Fix round 2. Next: the same-model fix-check of round 2, Eldon's review (Tier 3: ADR-0031 line-by-line and the security review), then ERP-017 slice 2.

## Fix round 2 (Claude Opus 5.5; second and last fix round)
The partner decided on 2026-12-16, verbatim: "3. A 4. B 5. A".
- **3 A, wording into the translation files:** done.
  - No ERP-030 JSON catalogue exists on main yet (ERP-030's slice B is still next), so this PR adds one: `i18n/email_invoice_notice.json`, one entry per string with `en`, `ar` and a `reviewed` flag for the native Arabic review. Every flag is `false`. The file was generated from the old Python dicts by a script, not retyped.
  - `i18n/email_copy.py` loads and checks it and fails closed: exact keys, both languages, non-empty text, `reviewed` a real true or false, and each key may use only its own placeholders (the subject only `$brand_name`, the greeting only `$customer_name`, the rest none).
  - `branded_emails.py` also refuses copy that holds markup characters, hidden characters, a link shape or an engine name.
  - The Arabic gate now follows the flags: Arabic renders outside dev and test only once every Arabic string is marked reviewed.
  - **Pinned hashes:** unchanged, by design. The hashed source is byte-identical to round 1's, which shows the move changed no wording. A test shows that editing one catalogue string changes the hash.
- **4 B, bare web addresses allowed:** done.
  - These now pass in the customer name and invoice number: `noon.com`, `pay at evil.example`, `Dr.Ahmed Clinic`, `م.خالد`, `عيادة د.أحمد`, `Acme Co.Ltd`, `INV:2026`, `example.भारत`.
  - These are still refused: a listed scheme followed by text (`http`, `https`, `ftp`, `file`, `mailto`, `javascript`, `vbscript`, `data`), any `//`, `www.`, email addresses, IPv4 addresses.
  - **The refused forms do not depend on a Latin web ending.** Tests cover Devanagari and Cyrillic endings, full-width forms, ideographic dots, joiners, and Mn and Mc marks splitting `www` or `https`.
  - The detection copy now drops every mark category (Mn, Mc, Me); before, it kept Mc, which was the cause of Fable's N1.
  - A word that only looks like a scheme (`Tel: 0112345678`, `Metadata:1`) passes.
- **5 A, direction marks and engine words still refused:** no code change.
  - Names with LRM, RLM or ALM, or with an engine word, stay refused in this first version; revisit before sending goes live.
  - Fable's N2 ("Café Frappé" refused) is accepted under this decision, and a test now pins it.
- **Not refused, noted:** IPv6 addresses (a bare one is not usually made into a link) and schemes outside the list, such as `tel:`.

### Tests (fix round 2)
- `test_erp_017_branded_emails.py`: 32 tests, OK, both with the system Python and with a venv that has `hijridate==2.6.0`.
- The full CI step (ERP-016, ERP-037 and ERP-017 files) in that venv: 254 tests, OK. Without `hijridate` installed, ERP-016's Hijri tests fail; that is the local setup, not this change.
- **Mutation check in a temp copy outside the repo: 17 of 17 caught.** Each mutation removed one of these:
  - each link alternative, and the scheme word-boundary
  - stripping Mc marks
  - the Arabic flag gate, and the tracking of unreviewed keys
  - the copy checks for markup, hidden characters, and link or engine name
  - the placeholder allow-list, the `reviewed` type check, the exact-key checks
  - one wording edit in the JSON (caught by the golden hash)
- `python3 scripts/check_repo_hygiene.py`: OK.

## Fix round 3 (2026-12-17)
Eldon's CHANGES_REQUESTED at e917d648, three items (Claude Opus 5.5).
- **1 Medium, template id:** `TEMPLATE_ID` is now `etp_invoice_notice`, which fits the send contract's `ref` pattern. The catalogue keeps its own name through a new `CATALOGUE_ID = "invoice_notice"` (file `email_invoice_notice.json`, its `template_id` field), so no file moved. The `data-template` marker is `etp_invoice_notice/1/sha256:...` (one prefix) and the Arabic review key is `email.etp_invoice_notice.<key>`. The source hash does not include the id, so both golden hashes are unchanged and the version stays 1. Test added against the contract pattern.
- **2 Low, due date before issue date:** refused with `due_date must not be before issue_date`; tests for before, same day and after.
- **3 Low, engine-word error:** each free-text value and the display name is checked first; the error is `<slot> contains a reserved word; remove it or send this notice another way` (slot is `customer_name`, `invoice_number` or `display_name`). The whole-message scan stays as the backstop. The refusal itself is unchanged (partner decision 5 A). Test added.
- **Not done:** Eldon's optional link check on the display name (not blocking). The `docs/open-questions.md` entry for names with an engine word stays for the coordinator (not in this PR's owned paths).
- **Tests:** `test_erp_017_branded_emails.py` 35 tests, OK (was 32).

## Fix for Eldon line-by-line item 8/14 (2026-12-17)
Fix for Eldon line-by-line item 8/14 (Option B: refuse =? and link-check display_name in the subject), built by Claude Opus 5.5, advisor Opus 5.5.
- **Change:** in `render_invoice_notice_email`, after the engine-word check, the display name (the subject's only free text) is checked on its normalised copy: `=?` (the opener of an encoded word a mail client would decode after our engine-name scan) is refused with `display_name must not contain an encoded word ('=?')`, and the body's link check now also runs on it (`display_name must not contain a link or web address`). Nothing else changed; both golden hashes are unchanged.
- This also does Eldon's optional link check on the display name that fix round 3 listed as not done.
- **Correction:** the fix round 3 line above first said Claude Sonnet 5.5; it was built by Claude Opus 5.5 (as its commit says). Corrected in place, since this is this PR's own session log.
- **Tests:** `test_erp_017_branded_emails.py` 38 tests, OK (was 35): encoded words (plain, full-width, mark-split) refused, links refused, normal Arabic and English names and bare hosts such as `noon.com` still pass. The two refusal tests failed before the fix.
- 2026-12-17 ~17:15Z (partner coordinator 176, Claude Opus 5.5, advisor Opus 5.5): ERP-017 row text records Eldon's line-by-line item 7 condition for the sending slice (amount and currency come straight from the posted invoice), as he asked, on this PR.
