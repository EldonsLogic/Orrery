# Session log: erp-019-hijri-date-quote-po

Date: 2026-12-10
Author: partner
Tool and model: claude-code / Claude Sonnet 5.5 (builder sub-agent, no git writes)
Plan IDs: ERP-019

## Summary
ERP-019 slice 1: the branded quotation and purchase order can print a numeric Hijri (Umm al-Qura) issue date under the Gregorian one, off unless the company settings enable it.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/branded_documents.py`: new `_hijri_rows` (about line 507); both commercial renderers take `locale` and `compliance_profile` and add the row after the issue date.
- `apps/engine/change_engine/change_engine/tests/test_erp_016_branded_templates.py`: new `TestCommercialHijriDate` (9 tests).
- This log.

## Behaviour
- Computed from the stored Gregorian `issue_date` with the existing `i18n/hijri.py` converter. A `hijri_date` in the payload is never read.
- Settings are resolved by the existing `display_enabled`; default off, so default output is unchanged. Unusable settings raise (`invalid_locale`).
- Outside the range (before 1365 AH per Q-145, or past the converter's table at 1500 AH) or with no converter: the row is omitted and a warning with the reason code is logged, as the tax invoice does. The document still prints on its Gregorian date.
- With Arabic-Indic digits, left-to-right marks keep year-month-day order. Without them a browser shows the year last.
- No change to the locked layout, the label catalogue or the tax invoice. The label is the existing `hijri_date` pair.

## Tests and checks
- `test_erp_016_branded_templates` and `test_erp_037_review_lows` together, with `PYTHONPATH=apps/engine/change_engine:.` and `hijridate==2.6.0` in a virtualenv: 212 tests, OK.
- Default renders of the four document kinds and three tax invoice Hijri variants: identical hashes before and after.
- Quote (Arabic-Indic digits) and purchase order (Western digits) viewed in headless Chrome: row under the issue date, right-to-left page, year-month-day order.
- `check_repo_hygiene.py`: OK. `check_docs.py`: 0 errors, 1 warning (a broken link in an older log, not touched here). `check_lanes.py --actor sayegh9`: OK (the changes were not yet committed, so CI is the real lane check).
- Not run: the real-bench tests and any PDF engine render.

## Decisions
- None needing an ADR.

## Open items
- ERP-019 is not finished: `valid_until` and `required_by` have no Hijri date (needs new labels, so an Arabic review); nothing passes company settings to these renderers yet; announced moon-sighting overrides are not consulted.
- The tax invoice (`bilingual_tax_invoice.py`, not edited here) prints Arabic-Indic Hijri numbers with the year last, and does not apply the Q-145 floor. A native Arabic reader should confirm the wanted order.

## Advisor
- Three calls: before writing, one to settle a conflict with its first advice, and before finishing.

## Tokens or cost
Unknown.

## Next step
Coordinator: set ERP-019 to `doing` in PLAN.md, commit, open the PR, get a different-model review.
