"""Company fiscal-year boundaries, Gregorian or Hijri, from a country pack (CMP-025).

Spec: docs/specs/company-fiscal-year.md. The pack and its override merger are read only through
`resolve_country_pack` (CMP-021). Hijri boundaries come from the pinned Umm al-Qura tables (`hijridate`, CMP-022),
never from hand-computed lunar arithmetic. Boundaries are stored and returned in Gregorian (RULES 31); the Hijri
start is a rule mapped to Gregorian dates per year. Pure and deterministic: no model calls, no network, no clock.

Every refusal raises `CalendarSettingsError` with a stable code; nothing is guessed or rolled over.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import MINYEAR, date, timedelta
from pathlib import Path
from typing import Any

from components.compliance.country_pack import resolve_country_pack

from .settings import CalendarSettingsError

# Q-145 (answered): Hijri dates before 1365 AH are refused until the Umm al-Qura table is confirmed against the
# official calendar. The library's own table starts earlier (1343 AH), so this floor is enforced here.
MIN_HIJRI_YEAR = 1365

# Umm al-Qura months have 29 or 30 days, and every month has 29 days in at least one year of 1365 to 1500 AH in the
# pinned table (a test re-checks both). Like 29 February, a start must exist in every year, so a Hijri start day
# above 29 is refused when settings are built (partner decision 2026-12-10: day 30 is refused at save).
HIJRI_START_MAX_DAY = 29

FISCAL_YEAR_TYPES = ("gregorian", "hijri")
# The values `evidenceStatus` may take in a pack (pack.schema.json).
EVIDENCE_STATUSES = ("verified_official", "secondary", "unverified")
# Top-level keys of a resolved `company.locale` (pack.schema.json `localeDefaults`). Anything else, including a
# dotted key such as "fiscalYear.startDay" that the framework merges as a junk top-level key, is refused.
LOCALE_KEYS = frozenset(
    ("timezone", "calendar", "week", "workingTime", "fiscalYear", "holidays", "numberSystem", "currency")
)
_FISCAL_YEAR_KEYS = ("type", "startMonth", "startDay")

# Q-145 boundary order: company override, then announced date, then computed. Only `computed` is built; no schema
# field holds a fiscal-boundary override or an announced boundary yet (see the spec, "Not built").
SOURCE_COMPUTED = "computed"
NOT_BUILT_SOURCES = ("company_override", "announced")


def _library():
    try:
        from hijridate import Gregorian, Hijri
    except ImportError:
        raise CalendarSettingsError("calendar_unavailable") from None
    return Gregorian, Hijri


def _check_date(value: Any) -> date:
    if type(value) is not date:  # rejects datetime, str, None
        raise CalendarSettingsError("invalid_date")
    return value


def _is_int(value: Any) -> bool:
    return type(value) is int  # rejects bool


@dataclass(frozen=True)
class FiscalYearSettings:
    """A company's fiscal-year rule after pack defaults and company overrides are merged.

    `start_explicit` is true only when the company's own nested `fiscalYear` override set both the start month and
    the start day (and, for a Hijri year, `type: hijri` in the same object). Only `resolve_fiscal_year_settings`
    output may reach tax or period code; direct construction is for tests and is not checked against the pack.
    """

    country_code: str
    pack_id: str
    pack_version: str
    evidence_status: str  # from the pack; "unverified" until its facts are verified
    year_type: str  # "gregorian" or "hijri"
    start_month: int
    start_day: int
    start_explicit: bool

    def __post_init__(self) -> None:
        # Exact types: a str subclass could override __eq__ to pass a membership test.
        if not all(type(v) is str for v in (self.country_code, self.pack_id, self.pack_version)):
            raise CalendarSettingsError("invalid_fiscal_year_settings")
        if type(self.evidence_status) is not str or self.evidence_status not in EVIDENCE_STATUSES:
            raise CalendarSettingsError("invalid_evidence_status")
        if type(self.year_type) is not str or self.year_type not in FISCAL_YEAR_TYPES:
            raise CalendarSettingsError("invalid_fiscal_year_type")
        if not (_is_int(self.start_month) and _is_int(self.start_day) and type(self.start_explicit) is bool):
            raise CalendarSettingsError("invalid_fiscal_year_start")
        if self.year_type == "hijri" and not self.start_explicit:
            # Q-888 (partner decision, extends Q-145 beyond the zakat year): a Hijri fiscal year has no default
            # start for any purpose; the pack's start is not the company's choice.
            raise CalendarSettingsError("hijri_start_not_explicit")
        if self.year_type == "gregorian":
            # Year 1 is not a leap year, so this refuses 31 February, 31 April and 29 February alike: a start must
            # exist in every Gregorian year.
            try:
                date(MINYEAR, self.start_month, self.start_day)
            except (ValueError, OverflowError):
                raise CalendarSettingsError("start_date_not_exist") from None
        else:
            # Month 1 to 12 and a day of 1 to 29 (a day every month has in every year). The day is checked against
            # the table again for each year it is used (fiscal_year_containing), as defence in depth.
            _, Hijri = _library()
            try:
                Hijri(MIN_HIJRI_YEAR, self.start_month, 1)
            except (ValueError, OverflowError):
                raise CalendarSettingsError("start_date_not_exist") from None
            if not 1 <= self.start_day <= HIJRI_START_MAX_DAY:
                raise CalendarSettingsError("start_date_not_exist")


@dataclass(frozen=True)
class FiscalYear:
    """One fiscal year: Gregorian first and last day (both inclusive) and where the boundary came from."""

    year_type: str
    start: date
    end: date
    start_year: int  # Gregorian year of `start`, or the Hijri year of `start` for a Hijri fiscal year
    source: str  # "computed" (the only layer built)
    evidence_status: str


def _same(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def _company_fiscal_year(resolved_fy: dict[str, Any], company_locale: Any) -> dict[str, Any]:
    """The company's own nested `fiscalYear` override (empty if none), checked against the merged values."""
    if company_locale is None:
        return {}
    if not isinstance(company_locale, dict):
        raise CalendarSettingsError("invalid_company_locale")
    if any(type(k) is not str or k not in LOCALE_KEYS for k in company_locale):
        raise CalendarSettingsError("invalid_locale_keys")
    own = company_locale.get("fiscalYear", {})
    if not isinstance(own, dict) or any(type(k) is not str or k not in _FISCAL_YEAR_KEYS for k in own):
        raise CalendarSettingsError("invalid_company_locale")
    # The merged value must be the company's own value: refuses a company locale that is not the one the pack was
    # resolved with.
    if any(not _same(own[k], resolved_fy.get(k)) for k in own):
        raise CalendarSettingsError("fiscal_year_override_mismatch")
    return own


def fiscal_year_settings_from_pack(resolved_pack: dict[str, Any], company_locale: Any) -> FiscalYearSettings:
    """Fiscal-year settings from the output of `resolve_country_pack` and the `company_locale` it was resolved with.

    Whether the start is the company's own is read from the nested `fiscalYear` object of `company_locale`, never
    from the framework's `appliedOverrides` bookkeeping (which records dotted top-level keys as if they were nested).
    `company_locale=None` means no override: a Hijri year is then refused.
    """
    locale = resolved_pack["locale"]
    if any(type(k) is not str or "." in k or k not in LOCALE_KEYS for k in locale):
        raise CalendarSettingsError("invalid_locale_keys")
    fy = locale["fiscalYear"]
    own = _company_fiscal_year(fy, company_locale)
    start_explicit = "startMonth" in own and "startDay" in own
    if fy.get("type") == "hijri":
        # M1: a month and day count for a Hijri year only when set together with `type: hijri` in the same object.
        start_explicit = start_explicit and _same(own.get("type"), "hijri")
    return FiscalYearSettings(
        country_code=resolved_pack["countryCode"],
        pack_id=resolved_pack["packId"],
        pack_version=resolved_pack["version"],
        evidence_status=resolved_pack["evidenceStatus"],
        year_type=fy["type"],
        start_month=fy["startMonth"],
        start_day=fy["startDay"],
        start_explicit=start_explicit,
    )


def resolve_fiscal_year_settings(
    country_code: str,
    packs_dir: Path,
    company_locale: dict[str, Any] | None = None,
    *,
    version: str | None = None,
    pack_id: str | None = None,
    allow_test_packs: bool = False,
    allow_unpinned: bool = False,
    environment: str = "production",
) -> FiscalYearSettings:
    """Pack defaults plus `company.locale` overrides, then this module's fail-closed checks.

    Pack and override errors (`CountryPackError` subclasses, for example a Hijri type in a pack that allows only
    Gregorian) propagate unchanged.
    """
    pack = resolve_country_pack(
        country_code, packs_dir, company_locale, version=version, pack_id=pack_id,
        allow_test_packs=allow_test_packs, allow_unpinned=allow_unpinned, environment=environment,
    )
    return fiscal_year_settings_from_pack(pack, company_locale)


def _gregorian_start(settings: FiscalYearSettings, year: int) -> date:
    return date(year, settings.start_month, settings.start_day)


def _gregorian_year(settings: FiscalYearSettings, day: date) -> tuple[date, date, int]:
    try:
        start = _gregorian_start(settings, day.year)
        if start > day:
            start = _gregorian_start(settings, day.year - 1)
        next_start = _gregorian_start(settings, start.year + 1)
        return start, next_start - timedelta(days=1), start.year
    except (ValueError, OverflowError):
        raise CalendarSettingsError("calendar_range") from None


def _hijri_start(settings: FiscalYearSettings, Hijri: Any, year: int) -> date:
    """Gregorian date of the Hijri start in `year`. A day that month does not have that year is refused (settings
    already refuse any day above 29; this check stays in case the settings were altered after construction)."""
    try:
        first = Hijri(year, settings.start_month, 1)
    except (ValueError, OverflowError):
        raise CalendarSettingsError("calendar_range") from None
    if settings.start_day > first.month_length():
        raise CalendarSettingsError("start_date_not_exist")
    try:
        g = Hijri(year, settings.start_month, settings.start_day).to_gregorian()
        return date(g.year, g.month, g.day)
    except (ValueError, OverflowError):
        raise CalendarSettingsError("calendar_range") from None


def _hijri_year(settings: FiscalYearSettings, day: date) -> tuple[date, date, int]:
    Gregorian, Hijri = _library()
    try:
        hijri_year = Gregorian(day.year, day.month, day.day).to_hijri().year
    except (ValueError, OverflowError):
        raise CalendarSettingsError("calendar_range") from None
    if hijri_year < MIN_HIJRI_YEAR:
        raise CalendarSettingsError("hijri_before_supported_year")
    start_year = hijri_year
    if _hijri_start(settings, Hijri, start_year) > day:
        start_year = hijri_year - 1
    if start_year < MIN_HIJRI_YEAR:
        # The fiscal year that holds `day` began before the supported floor (Q-145).
        raise CalendarSettingsError("hijri_before_supported_year")
    start = _hijri_start(settings, Hijri, start_year)
    next_start = _hijri_start(settings, Hijri, start_year + 1)
    return start, next_start - timedelta(days=1), start_year


def fiscal_year_containing(settings: FiscalYearSettings, day: date) -> FiscalYear:
    """The fiscal year that contains `day` (a Gregorian date), with Gregorian first and last days."""
    if not isinstance(settings, FiscalYearSettings):
        raise CalendarSettingsError("invalid_fiscal_year_settings")
    _check_date(day)
    if settings.year_type == "gregorian":
        start, end, start_year = _gregorian_year(settings, day)
    else:
        start, end, start_year = _hijri_year(settings, day)
    return FiscalYear(settings.year_type, start, end, start_year, SOURCE_COMPUTED, settings.evidence_status)
