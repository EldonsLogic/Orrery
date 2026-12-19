"""Working days from the company week (CMP-023) and the holiday calendar (CMP-024).

A working day is a weekday in the company's `work_days` that is not a holiday of `HolidayCalendar.holidays_between`
(all three layers, so announced dates and company overrides count). No clock: every answer follows from the two
inputs.

Every function returns a `WorkingDayAnswer`: the `value` (a bool, count or date) and `unannounced`, the holiday
occurrences the answer rests on that the pack has no announced dates for. The answer is `provisional` when that list
is not empty: an official announcement could still change it (partner decision 2 A, #815 fix round 1). This covers
every rule, Gregorian ones too (the UAE is reported to have moved National Day 2025: UNVERIFIED, spec section 7), and ordinary days near a
forecast holiday, not only the forecast holiday days: an answer is provisional when a day it rests on lies within
`ANNOUNCEMENT_MARGIN_DAYS` of a day of an unannounced occurrence. A company override does not clear the marker.

Fails closed (`CalendarSettingsError`):
- `unverified_holiday_rules`: the calendar has a rule with no source, or a query reaches a year before a rule's
  source covers it (`sourced_from`). A rule that is not confirmed is refused, never marked provisional.
- `incomplete_holiday_rules`: a calendar whose rules leave out something that changes working days (the Saudi
  compensation day of Article 24 (II), spec section 7).
- `calendar_range`: a query outside the supported Hijri range (1945-12-05 to 2077-11-16).
- `calendar_mismatch`, `unclassified_weekday`: settings and calendar from different packs, or a weekday in neither
  `work_days` nor `weekend_days` or in both. Q-608 was resolved on 2026-11-24: a half day becomes a per-weekday
  hours setting in a later schema PR; until then such a day is refused here, not guessed.
- `unconfirmed_week`: the working week is UNVERIFIED in every pack, so the company must have set it: the settings'
  applied overrides must contain both `week.weekendDays` and `workingTime.workDays` (#815 review, item 3).
These functions re-derive holidays from the pack version they are given: a closed period must keep the days it used
(spec section 7 open point), not call them again after a pack upgrade.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Union

from .holidays import HIJRI_MAX_YEAR, HIJRI_MIN_YEAR, HolidayCalendar, _hijri_span, _occurrence
from .settings import WEEKDAYS, CalendarSettingsError, CompanyCalendarSettings, _check_date, _library

_CHUNK = 31  # days of holidays fetched per step
_SEARCH_MAX = 366  # non-working days in fully empty fetches before next/previous gives up (about a year)
# Our own margin, not law (open point in spec section 7): how far from an unannounced occurrence's computed days an
# announcement may land. Covers a moon-sighting day plus a move to the start or end of the week.
ANNOUNCEMENT_MARGIN_DAYS = 7
# Calendars whose rules omit a working-day effect. sa.holidays: Article 24 (II) compensation day when an Eid or
# National Day falls on the weekly rest day (same source as the Saudi Eid rules; not computed, spec section 7).
_INCOMPLETE = {"sa.holidays"}  # every version, until the compensation day is computed
# The week is UNVERIFIED in every pack and is not a locked path, so it can change without an effective date: a
# company must set both of these (applied company overrides) before its working days are answered (review item 3).
_WEEK_PATHS = frozenset({"week.weekendDays", "workingTime.workDays"})
# A company override that a fetch touched but the answer may not need (review L3): retry that fetch day by day.
_OVERRIDE_CODES = {"holiday_override_target_missing", "holiday_override_conflict", "ambiguous_holiday_override"}


@dataclass(frozen=True)
class Unannounced:
    """A holiday occurrence with no announced dates in the pack: `computed` are its forecast days."""
    holiday_id: str
    occurrence_year: int  # Hijri year for a Hijri rule, Gregorian year for a Gregorian rule
    computed: tuple[date, ...]


@dataclass(frozen=True)
class WorkingDayAnswer:
    """`value` with the unannounced occurrences it rests on. Read `value` and `provisional` explicitly: truth testing
    and comparison with a plain value raise `TypeError`, so `if cal.is_working_day(d):` cannot pass silently."""
    value: Union[bool, int, date]
    unannounced: tuple[Unannounced, ...]  # sorted by first computed day and id

    @property
    def provisional(self) -> bool:
        return bool(self.unannounced)

    def __bool__(self) -> bool:
        raise TypeError("read WorkingDayAnswer.value and .provisional")

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, WorkingDayAnswer):
            raise TypeError("compare WorkingDayAnswer.value, not the answer")
        return (self.value, self.unannounced) == (other.value, other.unannounced)

    def __hash__(self) -> int:
        return hash((self.value, self.unannounced))


@dataclass(frozen=True)
class WorkingDayCalendar:
    """The caller must build `settings` and `holidays` for the same company (from one resolved pack and that
    company's `company.locale`): neither carries a company id, so only country, pack and version are checked."""
    settings: CompanyCalendarSettings
    holidays: HolidayCalendar

    def __post_init__(self) -> None:
        s, h = self.settings, self.holidays
        if (s.country_code, s.pack_id, s.pack_version) != (h.country_code, h.pack_id, h.pack_version):
            raise CalendarSettingsError("calendar_mismatch")
        if not s.work_days or set(s.work_days) & set(s.weekend_days) \
                or set(s.work_days) | set(s.weekend_days) != set(WEEKDAYS):
            raise CalendarSettingsError("unclassified_weekday")
        if not _WEEK_PATHS <= set(s.applied_overrides):
            raise CalendarSettingsError("unconfirmed_week")
        if h.calendar_id in _INCOMPLETE:
            raise CalendarSettingsError("incomplete_holiday_rules")
        if any(r.source == "UNVERIFIED" for r in h.rules):
            raise CalendarSettingsError("unverified_holiday_rules")

    def _check_sourced(self, start: date) -> None:
        if any(r.sourced_from is not None and start.year < r.sourced_from for r in self.holidays.rules):
            raise CalendarSettingsError("unverified_holiday_rules")

    def _working(self, start: date, end: date) -> list[date]:
        """Working days from `start` to `end` inclusive, ascending."""
        self._check_sourced(start)
        off = {h.day for h in self.holidays.holidays_between(start, end)}
        return [d for d in (start + timedelta(days=i) for i in range((end - start).days + 1))
                if WEEKDAYS[d.weekday()] in self.settings.work_days and d not in off]

    def _unannounced(self, start: date, end: date) -> tuple[Unannounced, ...]:
        """Occurrences with no announcement whose computed days lie within the margin of `start` to `end`."""
        first, last = _hijri_span()
        margin = timedelta(days=ANNOUNCEMENT_MARGIN_DAYS)
        lo, hi = max(first, start - margin), min(last, end + margin)
        announced = {(a.holiday_id, a.occurrence_year) for a in self.holidays.announcements}
        Gregorian, _ = _library()
        hijri = range(max(HIJRI_MIN_YEAR, Gregorian(lo.year, lo.month, lo.day).to_hijri().year - 1),
                      min(HIJRI_MAX_YEAR, Gregorian(hi.year, hi.month, hi.day).to_hijri().year + 1) + 1)
        found = []
        for rule in self.holidays.rules:
            for year in hijri if rule.calendar == "hijri" else range(lo.year - 1, hi.year + 2):
                if (rule.holiday_id, year) in announced:
                    continue
                days = _occurrence(rule, year)
                if days and days[0] - margin <= end and days[-1] + margin >= start:
                    found.append(Unannounced(rule.holiday_id, year, days))
        return tuple(sorted(found, key=lambda u: (u.computed[0], u.holiday_id)))

    def _answer(self, value: Union[bool, int, date], start: date, end: date) -> WorkingDayAnswer:
        return WorkingDayAnswer(value, self._unannounced(start, end))

    def is_working_day(self, day: date) -> WorkingDayAnswer:
        day = _check_date(day)
        return self._answer(bool(self._working(day, day)), day, day)

    def count_working_days(self, start: date, end: date) -> WorkingDayAnswer:
        """Working days from `start` to `end`, both included."""
        start, end = _check_date(start), _check_date(end)
        if start > end:
            raise CalendarSettingsError("invalid_range")
        return self._answer(len(self._working(start, end)), start, end)

    def _fetch(self, lo: date, hi: date, forward: bool, left: int) -> list[date]:
        """Working days of `lo` to `hi` in walking order. If a company override in the range refuses, walk the range
        day by day and stop at the `left`th working day, so only a day the answer needs can refuse (review L3)."""
        try:
            found = self._working(lo, hi)
            return found if forward else found[::-1]
        except CalendarSettingsError as exc:
            if exc.code not in _OVERRIDE_CODES:
                raise
        found = []
        days = (lo + timedelta(days=i) for i in range((hi - lo).days + 1))
        for d in (days if forward else reversed(list(days))):
            found += self._working(d, d)
            if len(found) == left:
                break
        return found

    def _step(self, day: date, n: int) -> WorkingDayAnswer:
        """The `n`th working day after `day` (n > 0) or before it (n < 0); `day` itself is not counted. Each fetch is
        clamped to the days the calendar covers, so an answer just inside either end is still found. The answer
        rests on the days from the day after (or before) `day` to the result."""
        first, last = _hijri_span()
        floor = max([first, *(date(r.sourced_from, 1, 1) for r in self.holidays.rules if r.sourced_from)])
        forward, left, idle = n > 0, abs(n), 0
        cursor = day
        while True:
            if forward:
                if cursor >= last:
                    raise CalendarSettingsError("calendar_range")
                lo, hi = cursor + timedelta(days=1), min(last, cursor + timedelta(days=_CHUNK))
            else:
                if cursor <= floor:
                    raise CalendarSettingsError("calendar_range" if floor == first else "unverified_holiday_rules")
                lo, hi = max(floor, cursor - timedelta(days=_CHUNK)), cursor - timedelta(days=1)
            found = self._fetch(lo, hi, forward, left)
            if left <= len(found):
                result = found[left - 1]
                if forward:
                    return self._answer(result, day + timedelta(days=1), result)
                return self._answer(result, result, day - timedelta(days=1))
            left -= len(found)
            idle = 0 if found else idle + (hi - lo).days + 1
            if idle >= _SEARCH_MAX:
                raise CalendarSettingsError("no_working_day")
            cursor = hi if forward else lo

    def next_working_day(self, day: date) -> WorkingDayAnswer:
        """First working day after `day`."""
        return self._step(_check_date(day), 1)

    def previous_working_day(self, day: date) -> WorkingDayAnswer:
        """Last working day before `day`."""
        return self._step(_check_date(day), -1)

    def add_working_days(self, day: date, n: int) -> WorkingDayAnswer:
        """`n` working days after `day` (before it when `n` is negative); `day` is not counted, so it need not be a
        working day. `n` == 0 is refused (`invalid_count`): roll to a working day with next or previous instead."""
        day = _check_date(day)
        if type(n) is not int or n == 0:
            raise CalendarSettingsError("invalid_count")
        return self._step(day, n)
