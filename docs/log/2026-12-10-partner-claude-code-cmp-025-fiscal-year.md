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

## Fix round 1
Fixes for the round-1 RULES 42 review of PR #702 (Claude Fable 5.2, verdict FAIL at fd4e513b). Implementation sub-agent of the partner's coordinator (Claude Opus 5.5); no git writes.

- H1, fixed: `fiscal_year.py:150` `fiscal_year_settings_from_pack(resolved_pack, company_locale)` reads whether the start is the company's own from the nested `fiscalYear` of the raw `company_locale` (`:132`), never from `appliedOverrides`; a resolved locale with a top-level key outside the eight `localeDefaults` keys or containing "." is refused with `invalid_locale_keys` (`:158`), and so is such a key in `company_locale` (`:138`); a company value that differs from the merged one is refused with `fiscal_year_override_mismatch` (`:145`). The three review inputs (dotted keys, mixed nesting, Gregorian dotted keys) are refused (`test_fiscal_year.py:247`).
- M1, partly fixed: a Hijri start counts only when the company's own `fiscalYear` sets `type: hijri` with `startMonth` and `startDay` (`fiscal_year.py:164-165`; test `test_fiscal_year.py:294`, with a simulated Hijri-default pack). The review's literal example, `{"type": "hijri", "startMonth": 7, "startDay": 1}`, cannot be told apart from a deliberate 1 Rajab choice with the data available, so it is not refused; written as an open point for CMP-052 (spec section 7, item 6).
- M2, part fixed: a Hijri start day above 30 is refused when settings are built (`fiscal_year.py:112`, constant `HIJRI_MONTH_MAX_DAYS` at `:29`, checked against every month 1365 to 1500 AH by a test). Day 30 is unchanged (open founder decision).
- M3, fixed: exact `str` checks on `country_code`, `pack_id`, `pack_version`, `year_type`; `evidence_status` checked against `verified_official`, `secondary`, `unverified` (`fiscal_year.py:84-90`). The spec now says only `resolve_fiscal_year_settings` output may reach tax or period code.
- M4, fixed: tests for `FiscalYear.evidence_status` (`test_fiscal_year.py:90`, `:355`), the production default (`:308`), an unpinned call (`:313`) and an unknown environment (`:317`). Mutation run on a scratch copy: 22 mutants, 20 killed; the review's three survivors are now killed. Survivors: forcing only `allow_test_packs=True` (no shipped pack is testOnly) and dropping the Hijri `OverflowError` catch (the library raises `ValueError` there: equivalent). Reading `appliedOverrides` again for explicitness is killed by a test that passes no company locale.
- Lows: L1 fixed (`fiscal_year.py:102`, `:110`), L4 fixed (spec section 3; measured 353 to 356 days, not 353 to 355: a 1 Ramadan start gives 356 in 1368 AH), L5 fixed (`test_fiscal_year.py:389`), L8 fixed (spec section 1). Left open: L2, L3, L6, L7, L9, M5.
- Not touched: the loader defect (dotted top-level override keys accepted on main), described in spec section 7, item 5, as pre-existing and outside this PR.
- Tests: `python3 -m unittest discover -s components/compliance/company_calendar/tests -t .` (scratch venv, hijridate 2.6.0, jsonschema): 90 tests OK. `scripts/check_repo_hygiene.py`: OK. `scripts/check_docs.py`: 0 errors, 1 old warning in another founder's log (not mine).
- Advisor calls: 2 (before the approach, before done).

## Founder decision: Hijri day 30
Partner decision, 2026-12-10, verbatim: "Card2: refuse at save". Implemented by an implementation sub-agent of the partner's coordinator (Claude Opus 5.5) on top of 347acbb4; no git writes.

- Rule: a Hijri fiscal-year start day must be 1 to 29, checked when `FiscalYearSettings` is built, so `resolve_fiscal_year_settings` and `fiscal_year_settings_from_pack` refuse it too. Same rule as 29 February: a start must exist in every year. Code reused: `start_date_not_exist` (no new code). Constant `HIJRI_MONTH_MAX_DAYS = 30` replaced by `HIJRI_START_MAX_DAY = 29` (`fiscal_year.py:29`, check at `:112`). The per-year check in `_hijri_start` stays as defence in depth. Gregorian starts are unchanged; day 31+ stays refused.
- Tests: day 30 refused and day 29 accepted for all 12 months through all three entry points (new class `TestHijriDay30`), a Gregorian 30/31 regression pin, a day-29 start in a 29-day year, and the query-time check still refusing settings altered after construction. Changed, not deleted: `test_day_30_start_follows_the_table_per_year` (now expects the refusal at settings time), `test_no_month_in_the_supported_table_is_longer_than_the_max` (now checks every month has lengths exactly 29 and 30), the direct-construction case for day `HIJRI_MONTH_MAX_DAYS + 1` (now days 30 and 31), and the source scan's allowed literals (29 instead of 30).
- Spec: section 3 (allowed literal 29), section 4 `start_date_not_exist` row (the rule and the decision with its date), section 7 item 2 marked closed in place (number kept so the references to items 3 to 6 in this log and the PR body stay valid), section 9.
- Checks: `python3 -m unittest discover -s components/compliance/company_calendar/tests -t .` (scratch venv, hijridate 2.6.0, jsonschema): 95 tests OK. Mutants on a scratch copy (bound 30, bound 28, bound + 1, query-time check removed): all 4 killed. `scripts/check_repo_hygiene.py`: OK (4059 files). `scripts/check_docs.py`: 0 errors, 1 old warning in another founder's 2026-12-07 log (not mine).
- Advisor calls: 2 (before the approach, before done).
