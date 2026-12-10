# Company fiscal-year boundaries (CMP-025)

Status: draft
Owner: partner
Related: [ADR-0015](../decisions/ADR-0015-country-packs-calendars-locale.md), [company-calendar-settings.md](company-calendar-settings.md), [calendars-and-locale.md](../architecture/calendars-and-locale.md), [open-questions.md](../open-questions.md) Q-145, RULES 21 and 31

First slice of the CMP-025 row: a deterministic module at `components/compliance/company_calendar/fiscal_year.py` that answers one question: which fiscal year contains this date, and what are its first and last days. It reads a country pack only through `resolve_country_pack` (CMP-021) and Hijri dates only through the Umm al-Qura tables of the pinned `hijridate` 2.6.0 (CMP-022). It changes no pack, no pack schema, no contract and no other module. It makes no model call, no network call and does not read the clock.

## 1. Inputs
- `resolve_fiscal_year_settings(country_code, packs_dir, company_locale, version=..., environment=...)` resolves the pack with the company's `company.locale` overrides and returns an immutable `FiscalYearSettings`. A caller that already holds the output of `resolve_country_pack` can call `fiscal_year_settings_from_pack(resolved_pack)` instead.
- The setting is the pack's `localeDefaults.fiscalYear` merged with the company's `fiscalYear` override: `type` (`gregorian` or `hijri`), `startMonth`, `startDay`. The framework already checks the keys, the type against the pack's `allowedFiscalYearTypes`, month 1 to 12 and day 1 to 31.
- `start_explicit` is true only when the company override itself set both `fiscalYear.startMonth` and `fiscalYear.startDay` (read from the framework's `appliedOverrides`). A value equal to the pack's, set by the company, counts as explicit.
- `fiscal_year_containing(settings, day)` takes a Gregorian `datetime.date` (a `datetime`, string or `None` is refused).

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
- Hijri: the date is converted to its Umm al-Qura year with the pinned tables; the start is the configured Hijri month and day in that year or the year before, mapped to Gregorian through the tables; the end is the day before the next year's mapped start. The code holds no month lengths, year lengths or leap rules; a source test fails if a literal number other than 0, 1 and the Q-145 floor appears in the module.
- A Hijri fiscal year is about 354 or 355 days long, so its Gregorian boundaries move about 11 days earlier each year. That is the table's result, not a computed rule.

## 4. Refusals (fail closed)
Every refusal raises `CalendarSettingsError` (from `settings.py`) with a stable code and no customer data in the message.

| Code | When |
|---|---|
| `hijri_start_not_explicit` | Hijri type without a start set by the company. A company that sets only `type: hijri` inherits the pack's 1 Muharram after the merge; that is not its choice and is refused. Setting only the month or only the day is refused too. This is a reading of Q-145, not a recorded decision (section 7). |
| `start_date_not_exist` | Gregorian: a start that does not exist in every year, checked when the settings are built (31 February, 31 April, 29 February and so on). Hijri: a month outside 1 to 12 or a day below 1 when the settings are built; then, for each query, a day the month does not have in the Hijri year of either boundary (day 31 always; day 30 in a year where that month has 29 days). |
| `hijri_before_supported_year` | Q-145: a date whose Hijri year is before 1365 AH, or a date whose fiscal year began before 1365 AH (for example a start of 1 Rajab and a date in Rabi al-Awwal 1365). The library's own table starts at 1343 AH, so this module enforces the floor itself. |
| `calendar_range` | A date or boundary outside the pinned table (1343 to 1500 AH, Gregorian 1924-08-01 to 2077-11-16 as observed with 2.6.0; a fiscal year that starts in 1500 AH needs a 1501 boundary and is refused), or a Gregorian date at the very ends of the standard library's range. |
| `invalid_date`, `invalid_fiscal_year_type`, `invalid_fiscal_year_start`, `invalid_fiscal_year_settings` | Wrong input types or values, for a caller that builds `FiscalYearSettings` directly. |
| `calendar_unavailable` | The Hijri library is not installed. |

Leap years: a Gregorian fiscal year spanning February ends on 29 February in a leap year and 28 February otherwise, because the end is always the day before the next start. A start of 29 February is refused rather than moved to 28 February or 1 March: moving it is an accounting choice nobody has made.

## 5. Not built
- Zakat periods and the Saudi zakat report: CMP-013 (moved there by GOV-088). Whether zakat needs a Hijri year (`packs/sa/0.1.0/evidence.json`, the fiscal-year claim) is CMP-013's question and is not answered here.
- Storing fiscal period rows (months, quarters, years) and wiring them into the engine, period closing and locking: CMP-052 (calendar wiring). This module only computes boundaries.
- The company-override and announced-date boundary layers of Q-145's order (company override, then announced date, then computed): no schema field holds a fiscal-boundary override or an announced boundary (`fiscalYear` has only `type`, `startMonth`, `startDay`), so only `computed` is built. The module lists the two missing layers in `NOT_BUILT_SOURCES`. Adding them needs a pack schema or contract change and its own plan row.
- A change of fiscal-year type, and the transition year it creates, is a rigid-zone change (calendars-and-locale.md, "Fiscal year and periods"); this module computes one rule at a time and has no transition handling.
- VAT filing periods follow the tax authority's rules in the pack, independent of the company fiscal year; not here.

## 6. Accuracy caveat
Hijri boundaries are only as good as the pinned Umm al-Qura table, whose accuracy against the official Saudi calendar is UNVERIFIED (Q-145, licence register row for `hijridate`). The test expectations are the table's own conversions; they pin behaviour, not the official calendar. Because fiscal boundaries drive tax returns and period locks, a Saudi accountant should spot-check Hijri month starts before a Hijri fiscal year is used for a real filing.

## 7. Open points for the partner
1. Hijri start with no default. Q-145 answered "no default" for the Hijri start of the zakat year. This module applies it to every Hijri fiscal year, because the Saudi pack ships a 1 Muharram start that a Hijri company would otherwise inherit silently. This is a reading, not a recorded decision; it is not written to `docs/open-questions.md` in this slice.
2. Hijri day 30. A start on day 30 works only in years where that month has 30 days at both boundaries and is refused in the others. The alternative is to refuse day 30 when the settings are built. Every Hijri month has 29 days in at least one year of 1365 to 1500 AH in the pinned table.
3. Where the checks live. The two settings checks (explicit Hijri start, a start that exists) belong in the framework's post-merge validation in `components/compliance/country_pack/loader.py`. They sit in this module for now because that file is changed by open PR #676.
4. Trust boundary. The pack's `allowedFiscalYearTypes` is enforced by the framework inside `resolve_fiscal_year_settings`. A `FiscalYearSettings` built directly, or `fiscal_year_settings_from_pack` given a hand-built dict, is not re-checked against it (the resolved pack no longer carries the constraints), and a dict of the wrong shape raises a plain `KeyError` (still a refusal, not a coded one). Production callers go through `resolve_fiscal_year_settings` or pass its `resolve_country_pack` output unchanged.

## 8. Follow-ups after PR #676 merges
- Export the new names from `components/compliance/company_calendar/__init__.py`.
- Cross-link this spec from [company-calendar-settings.md](company-calendar-settings.md) and [calendars-and-locale.md](../architecture/calendars-and-locale.md).
- Add CMP-025 to the `hijridate` uses in the [licence register](../legal/licence-register.md).
- Consider folding the checks of section 7 item 3 into the framework.

## 9. Tests
`components/compliance/company_calendar/tests/test_fiscal_year.py`, run by the existing CMP-023 step of `.github/workflows/tests.yml` (it discovers the whole `company_calendar/tests` folder). It covers each market's pack default, a Gregorian non-January start, first and last days, leap years and 29 February, Hijri with an explicit start, each refusal above, the framework's refusal of Hijri outside Saudi Arabia, and a source scan for literal numbers and model, network or clock use. The CMP-023 constant scan in `test_company_calendar.py` reads only `settings.py`, so this file runs its own scan.
