# Session log: cmp-025-fiscal-year

Date: 2026-12-10
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: CMP-025

## Summary
Built the first CMP-025 slice: a deterministic module that returns the fiscal year containing a date (Gregorian first and last day, Gregorian or Hijri rule) for every phase-1 market, with fail-closed refusals, tests and a spec. Implementation sub-agent of the partner's coordinator; no git writes.

## Files touched
- `components/compliance/company_calendar/fiscal_year.py` (new): `FiscalYearSettings` with its checks in `__post_init__` (line 69: Hijri start must be set by the company, a Gregorian start must exist in every year, a Hijri month and day are sane), `fiscal_year_settings_from_pack` (line 109, explicit start read from `appliedOverrides`), `resolve_fiscal_year_settings` (line 125, wraps `resolve_country_pack`), `_hijri_year` (line 178, Umm al-Qura via the pinned `hijridate`, 1365 AH floor of Q-145 at lines 185 and 191), `fiscal_year_containing` (line 197). Boundary source is `computed`; `NOT_BUILT_SOURCES` lists the company-override and announced layers of Q-145.
- `components/compliance/company_calendar/tests/test_fiscal_year.py` (new): 30 tests (pack defaults of SA, AE, EG, QA; Gregorian non-January start; first and last days; leap years and 29 February; Hijri explicit start; day 30 per year; day 31; type-only and month-only Hijri refused; Hijri refused by the framework outside SA; pre-1365 date and pre-1365 fiscal-year start; table edges; input types; source scan for literal numbers and model, network or clock use).
- `docs/specs/company-fiscal-year.md` (new): inputs, output, method, refusals, not built, accuracy caveat, open points, follow-ups after PR #676.
- This log.

## Tests and checks
- `python3 -m unittest discover -s components/compliance/company_calendar/tests -t .` with `hijridate==2.6.0` and `jsonschema` in a throwaway virtual environment: 78 tests OK (48 existing, 30 new).
- Mutation checks: disabling the pre-1365 fiscal-year-start check fails one test; treating a month-only override as explicit fails another. Restored afterwards (file compared with the saved copy; a stale bytecode cache from the same-size restore was cleared, then the full folder ran again: 78 OK).
- `scripts/check_repo_hygiene.py`: OK. `scripts/check_docs.py`: 0 errors, 1 old warning in another founder's log (not mine). `scripts/check_no_engine_imports.py`: OK.

## Findings
- The CMP-023 constant scan (`test_company_calendar.py`, `TestSource`, around line 362) reads only `settings.py`; it does not cover `fiscal_year.py`. Not edited; the new test file runs its own scan (allowed literals 0, 1 and the Q-145 floor 1365).
- `hijridate` accepts 1364 AH (its table starts at 1343), so the 1365 floor is enforced in the module.
- Every Hijri month has 29 days in at least one year of 1365 to 1500 AH in the pinned table, so a day-30 start fails in some years.

## Decisions
- None recorded. The Hijri "no default start" rule applied to every Hijri fiscal year is a reading of Q-145, stated as an open point in the spec (section 7), not written to `docs/open-questions.md` (outside this task's paths).

## Open items
- Partner: confirm the Q-145 reading (explicit Hijri start for every Hijri fiscal year) and whether a Hijri day-30 start should be refused outright.
- After PR #676: export from `company_calendar/__init__.py`, cross-links in the calendar spec and architecture doc, licence-register `hijridate` use for CMP-025, fold the two checks into the framework's post-merge validation.
- Hijri boundaries rest on the pinned table, whose accuracy is UNVERIFIED (Q-145).

## Model and advisor
- Builder: Claude Opus 5.5. Advisor calls: 2 (before the approach, before done).

## Tokens or cost
Unknown.

## Next step
Coordinator: commit, push and open the CMP-025 PR (Tier 3 judged: fiscal boundaries drive tax returns and period locks). Later rows: CMP-013 (zakat periods), CMP-052 (period rows and engine wiring).
