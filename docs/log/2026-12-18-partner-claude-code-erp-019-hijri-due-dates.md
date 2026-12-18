# Session log: erp-019-hijri-due-dates

Date: 2026-12-18
Author: partner
Tool and model: claude-code / Claude Sonnet 5.5 (builder sub-agent, no git writes)
Plan IDs: ERP-019

## Summary
ERP-019 slice 2: when the Hijri issue-date row is enabled, the branded quotation also prints a numeric Hijri (Umm al-Qura) date under `valid_until`, and the purchase order under `required_by`. Same gate, same converter, same range rules as the issue date; no date arithmetic.

## Files touched
- `apps/engine/change_engine/change_engine/print_formats/branded_documents.py`: `_hijri_rows` takes an optional `label_key` (default `hijri_date`, so the delivery note is unchanged); the quote and the purchase order add a second call right after the due-date row.
- `apps/engine/change_engine/change_engine/print_formats/document_labels.py`: two new labels in `DOCUMENT_LABELS`, `valid_until_hijri` ("صالح حتى (هجري)" / "Valid Until (Hijri)") and `required_by_hijri` ("تاريخ التسليم المطلوب (هجري)" / "Required Delivery Date (Hijri)").
- `apps/engine/change_engine/change_engine/tests/test_erp_016_branded_templates.py`: `TestCommercialHijriDate` extended (8 new tests, 9 to 17; the "changes nothing else" test updated).
- This log.
- Not touched: `document_layout.py` (see below), `docs/PLAN.md`, ADRs, `.github/workflows/tests.yml`.

## Behaviour
- Gate: the existing `_hijri_rows` call, so off by default, off unless the settings enable it, unusable settings raise `invalid_locale`.
- A due date the calendar cannot give (before 1365 AH per Q-145, past 1500 AH, or no converter) omits only that row and logs the reason code; the issue-date row and the document are unaffected.
- With Arabic-Indic digits the left-to-right marks keep year-month-day order, as on the issue row.
- The due-date row is never read from the payload; it is computed from the stored Gregorian due date, which stays the date of record.

## Corrections to the task note (pick5.md section 5)
- "Add the labels to `UNREVIEWED_ARABIC_LABELS`" needs no separate edit: that set is `frozenset(DOCUMENT_LABELS)`, so any key added to `DOCUMENT_LABELS` is unreviewed automatically. A test pins this.
- `document_layout.py` needed no change: the locked header labels (`_ar(...)` specs) list only the required labels and an extra meta row is allowed (the issue-date Hijri row already is). The "duplicated Hijri date row" check matches only the `hijri_date` label, which is why the due-date rows have their own labels. Reusing `hijri_date` for a second row would have broken that check.
- Production already refuses a quote or purchase order for any unreviewed label (`valid_until` itself is in `DOCUMENT_LABELS`), so "production refuses while the new labels are unreviewed" is only visible by isolating the new label; the new test does that by patching the unreviewed set to the one new key.

## Native Arabic review needed (ADR-0033)
The two Arabic labels are drafts: the Gregorian label plus "(هجري)". A native reader should confirm the wording, or prefer a different form such as "التاريخ الهجري". They stay in `UNREVIEWED_ARABIC_LABELS` until approved.

## Tests and checks
- Command (pick5 section 5), run in a scratch virtualenv with `hijridate==2.6.0` and pytest: `PYTHONPATH=apps/engine/change_engine python3 -m pytest .../test_erp_016_branded_templates.py .../test_erp_037_review_lows.py -q`: 230 passed, 1005 subtests passed. With `test_erp_017_branded_emails.py`, `test_cmp_046_uae_tax_invoice.py` and `test_erp_007_bilingual_tax_invoice.py` added (they import the labels module; run before the last test-layout edit): 373 passed, 1 skipped.
- Red on main (weak evidence): the final test file against `origin/main` sources fails every new test, but mostly at the label lookup (`KeyError: 'valid_until_hijri'`), plus the "changes nothing else" test and the missing log lines. The mutation checks below are the behavioural proof.
- Mutation checks (scratch copy, restored byte-identical): new labels not unreviewed (2 fail); gate not applied to due rows (6 fail); Q-145 floor skipped for due rows (1 fail); due row computed from the issue date (6 fail); purchase order row removed (8 fail); quote row placed before the due date (1 fail).
- `check_docs.py`: 0 errors, 1 warning (a broken link in an older log, not touched). `scan_secrets.py`: 0 hits. `check_repo_hygiene.py`: OK.
- Failed or not checked: the literal pick5 command fails on the system `python3` (no pytest, no `hijridate`), so it needs that virtualenv. Not run: headless-browser view of the new rows, PDF render, real-bench tests, `check_lanes.py`.

## Decisions
- None needing an ADR. The label wording is the open Arabic review above.

## Open items
- ERP-019 is not finished: nothing passes company settings to these renderers yet; announced moon-sighting overrides are not consulted (CMP-024); the tax invoice's Hijri order awaits a native reader.

## Advisor
- One call, before finishing (result saved in the result file). Advice taken: correct the counts, say the red-on-main evidence is weak, fill the log inline, note the venv, move assertions inside the subtests.

Model: Claude Sonnet 5.5

## Tokens or cost
Unknown.

## Next step
Coordinator: commit, open the PR (Tier 2, needs a different-model review), get the native Arabic review of the two labels before any customer sees them.
