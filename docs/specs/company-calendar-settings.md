# Per-company calendar and week settings (CMP-023)

Status: draft
Owner: partner
Related: [ADR-0015](../decisions/ADR-0015-country-packs-calendars-locale.md), [country-pack-framework.md](../compliance/country-pack-framework.md), [calendars-and-locale.md](../architecture/calendars-and-locale.md), RULES 31

First slice of the CMP-023 row: a deterministic settings module at `components/compliance/company_calendar/`. It reads a country pack only through `resolve_country_pack` (CMP-021) and the Umm al-Qura tables of `hijridate` 2.6.0 (CMP-022). It does not change the pack schema, the Blueprint contract or any pack.

## 1. Settings model
`resolve_calendar_settings(country_code, packs_dir, company_locale, version=..., environment=...)` returns an immutable `CompanyCalendarSettings` (a reduced period's labels are a sorted tuple of `(language, text)` pairs, so the settings can be hashed, copied, pickled and passed through `dataclasses.asdict`; `ReducedPeriod.label(language)` looks one up):

| Field | Source in `company.locale` / pack `localeDefaults` | Notes |
|---|---|---|
| `week_start` | `week.startDay` | Any weekday; need not be a work day. |
| `weekend_days` | `week.weekendDays` | 1 to 3 unique weekdays. |
| `work_days` | `workingTime.workDays` | Disjoint from `weekend_days`. A day in neither list is simply not a work day (rotas, half days). |
| `hours` | `workingTime.hours` | `from` before `to`, `HH:MM`. |
| `reduced_periods` | `workingTime.reducedPeriods` | `ramadan` (moves with the Umm al-Qura year) or `fixed_dates` (Gregorian from/to). Ramadan hours are one such period. |
| `number_system` | `numberSystem` | `western` or `eastern_arabic`, the existing Blueprint vocabulary (not `latn`/`arab`). |
| `timezone`, `country_code`, `pack_id`, `pack_version`, `evidence_status`, `applied_overrides` | pack | Carried so a caller can see which defaults were used and that the pack facts are still `unverified`. |

Behaviour: `is_weekend(d)`, `is_work_day(d)` (weekly pattern only; the holiday calendar is CMP-024), `week_start_date(d)`, `hours_on(d)` (reduced period hours, else regular hours, `None` on a non-work day, with `period_id` and `source` of `regular`, `fixed_dates` or `computed`), `ramadan_range(hijri_year)` and `format_digits(text)` (display only: ASCII digits to Eastern Arabic; stored and entered values stay ASCII, calendars-and-locale.md).

## 2. Defaults and allowed company overrides
Defaults come from the pack's `localeDefaults`. A company may override exactly the paths the pack lists in `overridesPolicy.overridablePaths`; for the four shipped packs that includes every setting above. The module adds no override rules of its own: the framework's allowlist, locked paths and post-merge invariants apply, and `company_locale` keys outside this module (fiscal year, holidays) are validated by the framework and left to their owners (CMP-025, CMP-024).

## 3. Ramadan
- Ramadan is Hijri month 9 in the Umm al-Qura tables of the pinned library; the code never computes lunar dates. The library covers 1343 to 1500 AH (Gregorian 1924-08-01 to 2077-11-16, as observed with 2.6.0).
- Where the tables are used and what happens outside them: `ramadan_range(year)` raises `calendar_range` for a year outside 1343 to 1500 AH. `hours_on(day)` raises `calendar_range` for a date outside the Gregorian span above only when it has to look the date up, that is when the day is a work day and at least one `ramadan` period exists. Without a `ramadan` period, on a non-work day, and in `is_weekend`, `is_work_day`, `week_start_date` and `fixed_dates` periods, no table is read, so an out-of-table date is answered normally.
- A `ramadan` period takes its dates only from the tables. A `ramadan` period that carries `gregorianFrom` or `gregorianTo` is refused with `invalid_reduced_period` (the pack framework accepts those keys on any rule; this module will not ignore them silently). A company that wants fixed dates uses `fixed_dates`.
- Ramadan hours are close to labour law, so the table accuracy against the official Saudi calendar is UNVERIFIED beyond the library's own claim: a Saudi accountant should spot-check the Ramadan month starts (and the pack's Ramadan hours) before these dates drive any legal, payroll or tax logic (licence register, hijridate row).
- The computed range can differ by a day from the announced one (moon sighting). The result carries `source: computed`. CMP-024 (section 7) has no announced-date layer yet, and when it comes it covers holidays only: Ramadan hours still follow the computed tables, and moving them with an announcement (Q-607) needs a later change to this module.
- A reduced period applies only on work days. If two periods match one date (for example a `ramadan` and an overlapping `fixed_dates` period) the module raises instead of picking one.

## 4. Validation and failure behaviour
Fail closed, no silent fallback:
- Unknown country, missing pack, rejected or locked override, invalid weekday, overlapping work and weekend days, bad `HH:MM`, unknown number system: the framework raises (`UnknownCountryError`, `PackNotFoundError`, `OverrideRejectedError`) and the module lets it propagate.
- `CalendarSettingsError` with a stable `code` (`invalid_date`, `invalid_year`, `invalid_text`, `calendar_range`, `calendar_unavailable`, `ambiguous_reduced_period`, `invalid_reduced_period`): non-`date` input (timestamps, strings), Hijri year or date outside the tables (where section 3 says the tables are used), a week start before the earliest representable date, library missing, ambiguous period, a `ramadan` period with Gregorian dates. Messages carry no customer data and no user-facing text; the UI maps codes through i18n.
- The time zone helper (CMP-026, `timezones.py`) raises the same `CalendarSettingsError`. Each of these codes needs an i18n mapping before a UI shows it:
  - `invalid_timezone`: not an IANA zone name. `localtime`, `posixrules` and `Factory` are refused too, and the pack framework refuses the same names in pack defaults and company overrides.
  - `invalid_datetime`: the stored instant is not a `datetime`.
  - `naive_datetime`: the stored instant has no UTC offset.
  - `not_utc`: the stored instant is not in a zone that is UTC all year (`timezone.utc`, `ZoneInfo("UTC")` or another fixed zero offset); a zone at zero offset only on some dates, such as `Europe/London` in winter, is refused.
  - `invalid_local_time`: the local time is not a `datetime`, or carries a time zone.
  - `invalid_repeated_choice`: `repeated` is not `earlier`, `later` or unset.
  - `nonexistent_local_time`: the clocks skipped that time.
  - `ambiguous_local_time`: the clocks showed that time twice and the caller did not say which.
  - `calendar_range` (listed above) also covers a conversion that leaves the representable date range.
- Inputs are never mutated; results are frozen.

## 5. Legal values are data, not code
The code enforces no statutory rule: no daily or weekly hour cap, no minimum Ramadan reduction, no weekend rule. Every working-time value is pack or company data and inherits the pack's evidence status (all four packs are `unverified`, see each pack's `evidence.json`). Reported figures that conflict with each other, for example Qatar Ramadan hours of 6 or 4 a day, stay UNVERIFIED in [qatar-research.md](../compliance/qatar-research.md) and are not encoded.

## 6. Tests
`components/compliance/company_calendar/tests/test_company_calendar.py`, run with `python3 -m unittest discover -s components/compliance/company_calendar/tests -t .` (needs `jsonschema` and `hijridate==2.6.0`). The pin in `.github/workflows/tests.yml` must equal the runtime pin in `apps/engine/change_engine/pyproject.toml`, and the installed library must equal it; a test fails when they differ (one source of truth: the engine package). Covers pack defaults for SA, AE, EG, QA, overrides and their rejection, day classification, week start, Ramadan 1447 and 1448 boundaries against the pinned tables, fixed-date periods, ambiguity, out-of-table dates, digits, hashing, copying and pickling of the settings, the source check for stray statutory or lunar constants, and the pin match.

`components/compliance/company_calendar/tests/test_timezones.py` (CMP-026) runs with the same command. Covers invalid and pseudo zones, UTC-only input, Cairo spring and autumn transitions, the zones without daylight saving, skipped and repeated local times, and a source check for hand-coded offsets.

## 7. Holidays (CMP-024)
`components/compliance/company_calendar/holidays.py`. `resolve_holiday_calendar(country_code, packs_dir, company_locale, ...)` (or `holiday_calendar_from_pack(resolved_pack)`, the same pattern as `fiscal_year.py`, which arrives with CMP-025 and is not on main yet) returns a frozen `HolidayCalendar`; `holidays_between(start, end)` returns the holidays in that inclusive Gregorian range, one `Holiday` per day and holiday, sorted, each with its `layer` and `source`. `settings.py` is unchanged; working-day functions that subtract holidays are not in this slice. This first slice has the computed layer and company overrides; the announced layer is slice 2, which starts after this slice merges (the publisher is decided, see Decided below).
- **Computed layer:** rules per `holidays.calendarRef` (`sa.holidays`, `ae.holidays`, `eg.holidays`, `qa.holidays`, version 0.1.0), each a fixed Gregorian span or an Umm al-Qura span within one Hijri year, given by an end day or by a number of days (a start on day 30 the month lacks that year is skipped, for 30 Ramadan). The rules sit in a table in the module (no data path exists outside pack version folders yet); each names its source URL and access date or says UNVERIFIED, and a day before the years its source covers is returned as UNVERIFIED.
  - UAE: all rules from the u.ae public holidays page (read 2026-12-10), which cites Cabinet Resolution No. 27 of 2024; the resolution and its effective date were not read, so days before 2025 are returned as UNVERIFIED.
  - Saudi Arabia (private sector): Eid al-Fitr is 4 days from the day after 29 Ramadan on the Umm al-Qura calendar (30 Ramadan to 3 Shawwal after a 30-day Ramadan, 1 to 4 Shawwal after a 29-day one) and Eid al-Adha is 4 days from the Day of Arafat, per Article 24 of the Implementing Regulations of the Labor Law in the ministry's PDF (https://www.hrsd.gov.sa/sites/default/files/2023-02/The%20Implementing%20Regulations%20of%20Labor%20Law%20and%20its%20Annexes.pdf, page 28, read 2026-12-10) and its knowledge-centre page (https://www.hrsd.gov.sa/en/knowledge-centre/articles/322, read 2026-12-10). That PDF is the 2020 edition: later amendments to Article 24 were not read, so days before 2020 are returned as UNVERIFIED, and a search-result snippet of an older circular giving each Eid as four to five working days (likely https://seu.edu.sa/media/2092/14391120_1.pdf, seen 2026-12-10, not opened) is UNVERIFIED (the consolidated text on hrdf.org.sa did not load). Founding Day and National Day stay UNVERIFIED: Article 24 puts National Day on the first day of Libra on the Umm al-Qura calendar, and the fixed 23 September is our reading, not checked year by year. Government employees are not covered; that their rules differ is UNVERIFIED.
  - Egypt and Qatar: every rule is UNVERIFIED.
  - Not computed (disclosed omissions): the Saudi compensation day when an Eid or National Day falls on the weekly rest day (Article 24 (II), same source; a payroll or working-day rule, not a holiday date); Qatar National Sports Day ([qatar-research.md](../compliance/qatar-research.md), UNVERIFIED there). The UAE, Egypt and Qatar fix Islamic holidays by moon sighting, so their computed Hijri dates are a forecast. Sham el-Nessim (Easter-based) is left to the announced layer, so it is not covered yet. Names are i18n keys `holiday.<id>`, not text.
- **Announced dates:** not in this slice. A pack whose `holidays.announcedDates` is not empty is refused (`untrusted_publisher`: no publisher path is built until slice 2), never silently ignored; a non-list is refused with `invalid_announcement`. A company cannot set `announcedDates` (not in `overridablePaths`).
- **Company override layer:** `company.locale.holidays.overrides` (`add`, `remove`, `move`) wins over the computed layer. The `reason` is optional, as in the Blueprint schema (partner decision 3 B): a present `reason` must be a string of at most 200 characters, else the override is refused; a missing, empty or blank one loads and is recorded as `NO_REASON` (`"no reason given"`) on `HolidayCalendar.overrides` (all three actions) and on the returned `Holiday.reason` (add and move; a remove returns no holiday, so its reason is only on `overrides`). `NO_REASON` is an audit value, not display text: a UI maps it through an i18n key, as with the refusal codes. A reason a company types as exactly "no reason given" cannot be told apart from the default. An `add` needs `labels` with `ar` and `en`, each 1 to 200 characters (the Blueprint `localizedText` shape; the locale-name pattern is not checked). A date may appear in only one override (as `date` or `movedTo`), so order never matters. An override is checked against the holidays only when a query range touches its date, so a stale override (for example one dated far ahead) loads and answers other ranges normally.
- **Supported range:** 1 Muharram 1365 to the last day of 1500 AH (1945-12-05 to 2077-11-16 with `hijridate` 2.6.0; Q-145).
- **Refusals** (`CalendarSettingsError` codes, each needing an i18n mapping before a UI shows it): `unknown_holiday_calendar` (no rules for the pack's calendar reference; an unknown country is refused earlier by the framework), `invalid_holiday_override` (bad shape, a `reason` that is not a string or is over 200 characters, non-ISO or compact date, `movedTo` equal to `date`, labels or `movedTo` on the wrong action), `holiday_override_conflict` (two overrides on one date, an add or move onto a holiday), `holiday_override_target_missing` (remove or move of a day that is not a holiday), `ambiguous_holiday_override` (remove or move of a day two holidays share, such as Armed Forces Day and Eid al-Adha in Egypt on 2014-10-06), `invalid_announcement` (pack `announcedDates` not a list), `untrusted_publisher` (pack `announcedDates` not empty), `calendar_range`, `invalid_range`, `invalid_date`.
- Tests: `components/compliance/company_calendar/tests/test_holidays.py`, same command as section 6.

## Open questions
Entered in [open-questions.md](../open-questions.md), owner partner, needed by G2, related CMP-023 and CMP-024:
1. [Q-606](../open-questions.md): may a company remove its Ramadan reduction or set longer hours than the pack default? Statutory minimums per country are UNVERIFIED, so the module allows it today.
2. [Q-607](../open-questions.md): should a moon-sighting announcement shift Ramadan hours the day it is announced? Needs the CMP-024 announced-date layer (slice 2; the publisher is decided, see below).
3. [Q-608](../open-questions.md): should a day that is neither a work day nor a weekend (for example a Friday half day) be modelled as its own setting? Not in this slice.

Still only here:
- CMP-024: how fast after a moon sighting the pack owner must publish an announced date. Not decided.
- Reviewer tier: proposed Tier 2 (settings reader, no tax or payroll maths). Raise to Tier 3 if the reviewer treats pack consumption as compliance code.

Decided (CMP-024):
- Who publishes announced holiday dates: the pack owner, through a pack patch release (partner decision 2 A). Slice 2 builds it after this slice merges; until then packs with announced dates are refused.
- Holiday override `reason`: optional, as in the Blueprint schema; a missing or blank one is recorded as "no reason given" (partner decision 3 B). The Blueprint schema is unchanged.
