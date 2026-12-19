# Session log: cmp-025-loader-dotted-keys

Date: 2026-12-19
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: CMP-025

## Summary
The country pack loader now refuses an override key it used to accept and ignore, and it runs the two fiscal-year settings checks itself. No pack, schema, contract or figure changed, and nothing about tax is calculated here.

## The defect, reproduced on main (adef4ba46)
`resolve_country_pack` accepted `{"fiscalYear.startDay": 5}`, `{"workingTime.hours.from": "01:00"}`, `{"week.weekendDays": ["mon"]}`, `{"holidays.overrides": []}` and `{"fiscalYear.foo": 1}`. It listed each in `appliedOverrides` and left the setting unchanged. It also accepted an unknown key such as `foo` when the pack's `overridablePaths` listed it. A plain unknown key was already refused for the shipped packs.

## Files touched
- `components/compliance/country_pack/loader.py`: refuses a key with a dot at any depth, and a top-level key that is not a `localeDefaults` key; `_check_fiscal_year_start` (explicit Hijri start, Q-888; a start that exists in every year); optional `code` on `OverrideRejectedError`; `HIJRI_START_MAX_DAY` moved here.
- `components/compliance/country_pack/tests/test_company_overrides.py` (new): 14 tests.
- `components/compliance/company_calendar/fiscal_year.py`: imports the constant; comments and docstrings. Its own checks stay for hand-built input.
- `components/compliance/company_calendar/tests/test_fiscal_year.py`: see Tests.
- `docs/specs/company-fiscal-year.md`: sections 1, 4, 7, 8 and 9.
- This log.

## Behaviour to review
- Codes: `invalid_locale_keys`, `hijri_start_not_explicit`, `start_date_not_exist`, the names the fiscal module already used. Every other refusal has `code` `None`.
- Through `resolve_fiscal_year_settings` these three now arrive as `OverrideRejectedError`, not `CalendarSettingsError`, with the same `code`. Both are `ValueError`. No code outside the package calls it yet.
- The checks run on every resolve. A refused fiscal year therefore also stops calendar and holiday settings for that company, and a future pack with a Hijri default would refuse every company without its own start. That follows Q-888 ("no default start for any purpose").

## Tests and checks
Python 3.12, `services/blueprint/requirements.txt` and `hijridate==2.6.0`, in a throwaway environment outside the repo.
- `python3 -m unittest discover -s components/compliance/country_pack/tests -t .`: 276 OK (262 before).
- `python3 -m unittest discover -s components/compliance/company_calendar/tests -t .`: 160 OK (158 before).
- The new loader tests against main's loader (with the constant defined in the test): 13 of 14 fail. Eight fail because main accepts the bad setting: dotted top-level keys, unknown keys a policy lists, key type, the Hijri start tests, the Gregorian start grid and the merged start. The other five fail only because main's error has no `code`. `test_nested_settings_still_apply` passes on both.
- Existing fiscal tests changed: eight assertions expect the loader's error class with the same code; the day-30 test asserted that the framework accepts day 30, so it now alters a resolved pack to day 30 and still expects this module's refusal; the literal-number scan no longer allows 29. No assertion was removed. Two tests were added: the framework and the module agree for every type, month and day (744 starts), and the module refuses a Hijri start the company did not choose.
- 16 one-line mutations on scratch copies, all caught: dot check off, or top level only; exact key type off; unknown-key check off; its code lost; fiscal check not called; explicit check off; type, month or day not required; Hijri limit 30 and 28; leap year used for the Gregorian check; Gregorian check always true; the module's own explicit check and day bound off.
- `scripts/check_docs.py`: 0 errors, 1 old warning in another founder's log. `scripts/scan_secrets.py`: 0 hits. `scripts/check_repo_hygiene.py` and `scripts/check_no_engine_imports.py`: OK.

## Not done here
- Exports in `company_calendar/__init__.py` and the cross-link in `company-calendar-settings.md`: #815 edits both files.
- The licence-register use line: it conflicts with #854, tried with `git merge-file`.
- The cross-link in `docs/architecture/calendars-and-locale.md` and a line in `docs/compliance/country-pack-framework.md`: outside this builder's paths.
- The exact text of all of these is in the builder's result for the coordinator.

## Limits
- An override value of the wrong shape, such as `{"numberSystem": ["x"]}`, still raises a plain `TypeError` from the loader. Old behaviour: refused, but not as a coded error.
- Values that a later module refuses rather than the loader: Gregorian dates on a `ramadan` reduced period (`settings.py`), and `movedTo` or `labels` on the wrong holiday action (`holidays.py`).
- Hijri month starts are still UNVERIFIED against the official calendar; a Saudi accountant checks them before a Hijri year is used for a real filing.
- A change of fiscal-year type without a restated start needs the previous settings: CMP-052.

## Decisions
None. Q-888, Q-145 and the partner's day-30 decision of 2026-12-10 are applied as recorded.

## Advisor calls
Two. Before the approach: keep the module's own checks, refuse dotted keys at every depth, reuse the module's code names, leave files of #815 and #854 alone. Before done: corrected three spec sentences (the literal-number scan, what has a code, what is refused at any depth).

## Tokens or cost
Unknown.

## Next step
RULES 42 review on a different model, then Eldon's Tier 3 line-by-line record. After #815 and #854 land, a small follow-up closes the row.

## 2026-12-19: review round 1 fixes
Round 1 (Claude Sonnet 5.5, at 9e0796777): APPROVE, security review PASS, 8 Low. Author of the fixes: Claude Opus 5.5. This section corrects the one above where they differ ("Every other refusal has `code` `None`", and the `TypeError` line under Limits).

ADR: [ADR-0015](../decisions/ADR-0015-country-packs-calendars-locale.md) applies (decision 3: a company may override only what the pack marks as overridable; decision 5: the per-company settings). No new decision is taken.

1. Fixed. Keys inside list entries follow the same rule as any other key. Nothing needs a dotted key there: the pack schema and the Blueprint allow only fixed names, and language codes inside `labels`. The labels of a company holiday now get the check the labels of a reduced period already had.
2. Fixed. `reducedPeriods: null` is refused, and so is null for every other setting.
3. Fixed. The loader works on a plain copy of the override, at most 8 levels deep, and checks types before comparing. Code: `invalid_company_locale`, a name the fiscal module already had. Every refused value now carries it, including ones that had no code (a Hijri year outside Saudi Arabia, for example). Only a locked path and a path the pack does not open still have no code.
4. Fixed for keys and values, in `OverrideRejectedError` itself: control, line-break and direction characters are escaped, and each text is at most 300 characters.
5. Fixed. The empty-key test now covers nested objects and list entries; removing the guard fails it.
6. Fixed for the pack. A default start that some year lacks is refused at load with `start_date_not_exist`. A Hijri default with a valid start still loads (Q-888 unchanged). The Blueprint schema part is a contract change and stays open until something calls it.
7. Fixed: the `fiscal_year.py` docstring, and ADR-0015 cited here and in the PR.
8. Fixed as a result of 3: the explicit Hijri start is read from the copy's own paths.

Found while fixing: a time such as `"17:00\n"`, or one with Arabic digits, passed the loader and then raised a plain `ValueError` when the calendar settings were built. Four patterns now match the exact text; pack validation uses them too.

Behaviour change to review: a holiday label whose key is not a language code (`{"ar": ..., "en": ..., "reason": ...}`) worked before and is now refused. The Blueprint schema already refuses it. Some holiday entries that `holidays.py` refused with `invalid_holiday_override` are now refused earlier, as `OverrideRejectedError` with `invalid_company_locale`. A fiscal year locked by the pack's `fiscalYearLocked` constraint, and a call that mixes a section given as null with a locked path, also carry that code now. One test from the first push changed its expected code from `None` to `invalid_company_locale` and was renamed (`test_type_the_pack_does_not_allow_is_refused_first`).

Checks: country pack suite 292 OK (276 before), company calendar suite 160 OK. 13 of the 16 new tests fail on 9e0796777; the other three guard behaviour that must not change. 31 one-line mutations: 30 caught; the survivor (checking the copy but then using the caller's object) makes no difference for JSON input. 6,000 random overrides on the old and new code: none newly accepted, accepted results identical, 358 plain Python errors before and 0 after. Docs check 0 errors and 1 old warning, secret scan 0 hits, hygiene and engine imports OK.

Not checked: the full repository suite.

Advisor calls: two (before the approach, before done).
