# Company fiscal-year boundaries (CMP-025)

Status: draft
Owner: partner
Related: [ADR-0015](../decisions/ADR-0015-country-packs-calendars-locale.md), [company-calendar-settings.md](company-calendar-settings.md), [calendars-and-locale.md](../architecture/calendars-and-locale.md), [open-questions.md](../open-questions.md) Q-145, RULES 21 and 31

First slice of the CMP-025 row: a deterministic module at `components/compliance/company_calendar/fiscal_year.py` that answers one question: which fiscal year contains this date, and what are its first and last days. It reads a country pack only through `resolve_country_pack` (CMP-021) and Hijri dates only through the Umm al-Qura tables of the pinned `hijridate` 2.6.0 (CMP-022). It changes no pack, no pack schema and no contract. A second slice put the settings checks into the country pack loader (section 7, items 3 and 5). It makes no model call, no network call and does not read the clock.

## 1. Inputs
- `resolve_fiscal_year_settings(country_code, packs_dir, company_locale, version=..., environment=...)` resolves the pack with the company's `company.locale` overrides and returns an immutable `FiscalYearSettings`. A caller that already holds the output of `resolve_country_pack` can call `fiscal_year_settings_from_pack(resolved_pack, company_locale)` instead, passing the same `company_locale` the pack was resolved with (`None` for no override).
- The setting is the pack's `localeDefaults.fiscalYear` merged with the company's `fiscalYear` override: `type` (`gregorian` or `hijri`), `startMonth`, `startDay`. The framework checks the keys, the type against the pack's `allowedFiscalYearTypes`, month 1 to 12 and day 1 to 31, then the explicit Hijri start and that the start exists in every year (section 4).
- `start_explicit` is true only when the company's own nested `fiscalYear` object sets both `startMonth` and `startDay`; for a Hijri year it must also set `type: hijri` in the same object, so a month and day stored for a Gregorian year and not restated with the type do not count. It is read from `company_locale` itself, never from the framework's `appliedOverrides` list. A value equal to the pack's, set by the company, counts as explicit. Each value the company's `fiscalYear` sets must equal the merged value (same type and value), or the call is refused.
- The resolved locale and `company_locale` may hold only the eight top-level keys of the pack schema's `localeDefaults` (`timezone`, `calendar`, `week`, `workingTime`, `fiscalYear`, `holidays`, `numberSystem`, `currency`); any other key, including a dotted one, is refused, by the framework first and by this module for a hand-built pack.
- `fiscal_year_containing(settings, day)` takes a Gregorian `datetime.date` (a `datetime`, string or `None` is refused). `day` is the company-local date: the caller converts a UTC instant with the company's `locale.timezone` before calling.

## 2. Output
An immutable `FiscalYear`:

| Field | Meaning |
|---|---|
| `year_type` | `gregorian` or `hijri` |
| `start`, `end` | First and last Gregorian day, both inclusive. `end` is the day before the next year's start. Stored dates are Gregorian (RULES 31). |
| `start_year` | The Gregorian year of `start`, or for a Hijri fiscal year the Hijri year in which it starts. No fiscal-year naming rule (by start or end year) is chosen here. |
| `source` | Where the boundary came from. Only `computed` exists (section 5). |
| `evidence_status` | Carried from the pack, `unverified` for all four shipped packs. |

Each market's pack default is a Gregorian year from 1 January (`PLATFORM-DEFAULT` in the pack evidence). Only the Saudi pack allows a Hijri fiscal year; the UAE, Egypt and Qatar packs allow only Gregorian, and the framework refuses a Hijri override there with `OverrideRejectedError`, which this module passes through unchanged.

## 3. How a boundary is found
- Gregorian: the start in the date's year, or in the year before when that start is later than the date; the end is the day before the following start. Each start is built with the standard library, so a day the month does not have is never rolled over.
- Hijri: the date is converted to its Umm al-Qura year with the pinned tables; the start is the configured Hijri month and day in that year or the year before, mapped to Gregorian through the tables; the end is the day before the next year's mapped start. The code holds no month lengths, year lengths or leap rules, only the largest Hijri start day, 29, defined in the country pack loader (a test checks against every month of the table that each month has 29 days in at least one year and never more than 30); a source test fails if a literal number other than 0, 1 and the Q-145 floor appears in the module.
- A Hijri fiscal year is 353 to 356 days long in the pinned table (measured for every start month and start days 1 to 29 from 1365 to 1499 AH; most are 354 or 355, a 1 Muharram start gives 353 in 1401 AH and a 1 Ramadan start gives 356 in 1368 AH), so its Gregorian boundaries move about 11 days earlier each year. That is the table's result, not a computed rule.

## 4. Refusals (fail closed)
Three codes are checked in the framework first: `invalid_locale_keys`, `hijri_start_not_explicit` and `start_date_not_exist`. From `resolve_country_pack`, and so from `resolve_fiscal_year_settings`, they arrive as `OverrideRejectedError` with that `code`; its message names the refused key, or the month and day. An `OverrideRejectedError` for another reason (a locked path, a type the pack does not allow, an unknown key inside a setting such as `{"week": {"foo": 1}}`) has `code` `None`. When one call has an unknown top-level key and other refused paths, the code is `invalid_locale_keys` and `errors` lists them all. This module's own refusals raise `CalendarSettingsError` (from `settings.py`) with the same codes and no customer data in the message; it repeats the three checks for a pack or settings built by hand.

The framework checks run on every `resolve_country_pack` call, so a company whose fiscal year is refused also gets no calendar or holiday settings until it is corrected.

| Code | When |
|---|---|
| `hijri_start_not_explicit` | Hijri type without a start set by the company. A company that sets only `type: hijri` inherits the pack's 1 Muharram after the merge; that is not its choice and is refused. Setting only the month or only the day is refused too, and so is a month and day set without `type: hijri` in the same `fiscalYear` object. Recorded decision Q-888 (partner, 2026-12-10): a Hijri fiscal year has no default start for any purpose, not only zakat. |
| `invalid_locale_keys` | The resolved locale or `company_locale` has a top-level key outside the eight `localeDefaults` keys, for example a dotted key such as `"fiscalYear.startMonth"`. The framework refuses them, and a dotted key at any depth of the override object; a pack whose `overridablePaths` lists an unknown key cannot allow it (section 7, item 5). |
| `invalid_company_locale` | `company_locale` is not an object, or its `fiscalYear` is not an object or has a key other than `type`, `startMonth`, `startDay`. |
| `fiscal_year_override_mismatch` | A value the company's `fiscalYear` sets differs from the merged value (same type and value required). Keys the given `company_locale` does not set are not compared, so a missing locale makes the start not explicit (a Hijri year is then refused) rather than raising this code. |
| `start_date_not_exist` | Gregorian: a start that does not exist in every year, checked when the settings are built (31 February, 31 April, 29 February and so on). Hijri: the same rule, a start must exist in every year: a month outside 1 to 12 or a day outside 1 to 29 is refused when the settings are built, through every entry point. Every Umm al-Qura month has 29 days in at least one year of 1365 to 1500 AH in the pinned table, so a day-30 start is refused up front (partner decision 2026-12-10, "refuse at save"), not in the first year that lacks it. Each query still checks the start day against the table for both boundaries, as defence in depth. |
| `hijri_before_supported_year` | Q-145: a date whose Hijri year is before 1365 AH, or a date whose fiscal year began before 1365 AH (for example a start of 1 Rajab and a date in Rabi al-Awwal 1365). The library's own table starts at 1343 AH, so this module enforces the floor itself. |
| `calendar_range` | A date or boundary outside the pinned table (1343 to 1500 AH, Gregorian 1924-08-01 to 2077-11-16 as observed with 2.6.0; a fiscal year that starts in 1500 AH needs a 1501 boundary and is refused), or a Gregorian date at the very ends of the standard library's range. |
| `invalid_date`, `invalid_fiscal_year_type`, `invalid_fiscal_year_start`, `invalid_fiscal_year_settings`, `invalid_evidence_status` | Wrong input types or values, for a caller that builds `FiscalYearSettings` directly: `country_code`, `pack_id`, `pack_version` and `year_type` must be exactly `str` (a subclass is refused), `evidence_status` one of `verified_official`, `secondary`, `unverified`, the start month and day exactly `int`; an out-of-range number (including one too large for the standard library) is refused with `start_date_not_exist`. |
| `calendar_unavailable` | The Hijri library is not installed. |

Leap years: a Gregorian fiscal year spanning February ends on 29 February in a leap year and 28 February otherwise, because the end is always the day before the next start. A start of 29 February is refused rather than moved to 28 February or 1 March: moving it is an accounting choice nobody has made.

## 5. Not built
- Zakat periods and the Saudi zakat report: CMP-013 (moved there by GOV-088). Whether zakat needs a Hijri year (`packs/sa/0.1.0/evidence.json`, the fiscal-year claim) is CMP-013's question and is not answered here.
- Storing fiscal period rows (months, quarters, years) and wiring them into the engine, period closing and locking: CMP-052 (calendar wiring). This module only computes boundaries.
- The company-override and announced-date boundary layers of Q-145's order (company override, then announced date, then computed): no schema field holds a fiscal-boundary override or an announced boundary (`fiscalYear` has only `type`, `startMonth`, `startDay`), so only `computed` is built. The module lists the two missing layers in `NOT_BUILT_SOURCES`. Adding them needs a pack schema or contract change and its own plan row.
- A change of fiscal-year type, and the transition year it creates, is a rigid-zone change (calendars-and-locale.md, "Fiscal year and periods"); this module computes one rule at a time and has no transition handling. It sees only the current `company_locale`, so it cannot tell a stored Gregorian start (say 1 July) to which `type: hijri` was later added from a deliberate choice of 1 Rajab: both arrive as `{"type": "hijri", "startMonth": 7, "startDay": 1}` and both are accepted (section 7, item 6).
- VAT filing periods follow the tax authority's rules in the pack, independent of the company fiscal year; not here.

## 6. Accuracy caveat
Hijri boundaries are only as good as the pinned Umm al-Qura table, whose accuracy against the official Saudi calendar is UNVERIFIED (Q-145, licence register row for `hijridate`). The test expectations are the table's own conversions; they pin behaviour, not the official calendar. Because fiscal boundaries drive tax returns and period locks, a Saudi accountant should spot-check Hijri month starts before a Hijri fiscal year is used for a real filing.

## 7. Open points for the partner
1. Closed: Hijri start with no default. Q-888 in [open-questions.md](../open-questions.md), answered by the partner on 2026-12-10 ("refuse until the company chooses a start, and record it as a decision."): a Hijri fiscal year has no default start for any purpose, not only zakat. Until the company sets its own start month and day, resolving its fiscal year is refused (`hijri_start_not_explicit`), and the country pack's 1 Muharram is never taken as the company's choice. It extends Q-145, which decided this for the zakat year only.
2. Closed: Hijri day 30. The partner decided on 2026-12-10 to refuse a day-30 start when the settings are built (section 4, `start_date_not_exist`). The number is kept so the references to items 3 to 6 stay valid.
3. Closed: where the checks live. The two settings checks (explicit Hijri start, a start that exists) run in the framework after the merge (`_check_fiscal_year_start` in `components/compliance/country_pack/loader.py`), so every caller gets them. The largest Hijri start day, 29, is defined there. This module keeps its own checks for hand-built input; a test compares the two for every type, month and day.
4. Trust boundary. The pack's `allowedFiscalYearTypes` is enforced by the framework inside `resolve_fiscal_year_settings`. A `FiscalYearSettings` built directly, or `fiscal_year_settings_from_pack` given a hand-built dict, is not re-checked against it (the resolved pack no longer carries the constraints), and a dict of the wrong shape raises a plain `KeyError` (still a refusal, not a coded one). Only the output of `resolve_fiscal_year_settings` may reach tax or period code; `fiscal_year_settings_from_pack` and direct construction are for tests and for a caller that passes `resolve_country_pack` output and its `company_locale` unchanged. Direct construction checks types and the evidence status, not the pack's constraints.
5. Closed: dotted and unknown override keys. `resolve_country_pack` used to accept a top-level override key such as `"fiscalYear.startDay"`: it listed it in `appliedOverrides`, merged it as a key nothing reads and ignored the value. This affected every locale setting. It now refuses a key that holds a dot, at any depth, and a top-level key that is not a `localeDefaults` key, with `invalid_locale_keys`.
6. Type change without a restated start. The row that wires settings (CMP-052), or a later CMP-025 slice that keeps the previous settings, must refuse a change of fiscal-year type that does not restate the start month and day; this module cannot see the previous settings (section 5).

## 8. Follow-ups
Done: the checks of section 7 item 3 and the key refusal of item 5 are in the framework.

Open, in files this slice does not own or that another open PR edits:

- Export the new names from `components/compliance/company_calendar/__init__.py`, and cross-link this spec from [company-calendar-settings.md](company-calendar-settings.md) (after #815).
- Cross-link this spec from [calendars-and-locale.md](../architecture/calendars-and-locale.md).
- Add CMP-025 to the `hijridate` uses in the [licence register](../legal/licence-register.md) (after #854).

## 9. Tests
`components/compliance/company_calendar/tests/test_fiscal_year.py`, run by the existing CMP-023 step of `.github/workflows/tests.yml` (it discovers the whole `company_calendar/tests` folder). It covers each market's pack default and its evidence status, the entry point's production default, unpinned and unknown-environment refusals, dotted and mixed override keys, a company locale that does not match the resolved pack, a Hijri month and day without the type alongside, a check that every month in the pinned table has 29 days in some year and never more than 30, a Hijri day-30 start refused and day 29 accepted for every month through each entry point (with Gregorian 30 and 31 starts unchanged), exact-type and evidence-status checks on direct construction, a Gregorian non-January start, first and last days, leap years and 29 February, Hijri with an explicit start, each refusal above, the framework's refusal of Hijri outside Saudi Arabia, and a source scan for literal numbers and model, network or clock use. The CMP-023 constant scan in `test_company_calendar.py` reads only `settings.py`, so this file runs its own scan. The framework's side is tested in `components/compliance/country_pack/tests/test_company_overrides.py`: dotted keys in every market, unknown keys that a pack policy lists, the explicit Hijri start, and every month and day of a Gregorian and a Hijri start.
