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

FISCAL_YEAR_TYPES = ("gregorian", "hijri")
_START_KEYS = ("fiscalYear.startMonth", "fiscalYear.startDay")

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

    `start_explicit` is true only when the company override set both the start month and the start day.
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
        if self.year_type not in FISCAL_YEAR_TYPES:
            raise CalendarSettingsError("invalid_fiscal_year_type")
        if not (_is_int(self.start_month) and _is_int(self.start_day) and type(self.start_explicit) is bool):
            raise CalendarSettingsError("invalid_fiscal_year_start")
        if self.year_type == "hijri" and not self.start_explicit:
            # Reading of Q-145 (not a recorded decision): a Hijri year has no default start; the pack's start is
            # not the company's choice. See the spec, "Open points".
            raise CalendarSettingsError("hijri_start_not_explicit")
        if self.year_type == "gregorian":
            # Year 1 is not a leap year, so this refuses 31 February, 31 April and 29 February alike: a start must
            # exist in every Gregorian year.
            try:
                date(MINYEAR, self.start_month, self.start_day)
            except ValueError:
                raise CalendarSettingsError("start_date_not_exist") from None
        else:
            # Month and a positive day are checked once here; whether the day exists is checked against the table
            # for each year it is used (fiscal_year_containing), since a Hijri month length changes by year.
            _, Hijri = _library()
            try:
                Hijri(MIN_HIJRI_YEAR, self.start_month, 1)
            except ValueError:
                raise CalendarSettingsError("start_date_not_exist") from None
            if self.start_day < 1:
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


def fiscal_year_settings_from_pack(resolved_pack: dict[str, Any]) -> FiscalYearSettings:
    """Fiscal-year settings from the output of `resolve_country_pack` (already validated by the framework)."""
    fy = resolved_pack["locale"]["fiscalYear"]
    applied = set(resolved_pack["appliedOverrides"])
    return FiscalYearSettings(
        country_code=resolved_pack["countryCode"],
        pack_id=resolved_pack["packId"],
        pack_version=resolved_pack["version"],
        evidence_status=resolved_pack["evidenceStatus"],
        year_type=fy["type"],
        start_month=fy["startMonth"],
        start_day=fy["startDay"],
        start_explicit=all(key in applied for key in _START_KEYS),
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
    return fiscal_year_settings_from_pack(pack)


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
    """Gregorian date of the Hijri start in `year`. A day that month does not have that year is refused."""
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
