"""Working days from the company week (CMP-023) and the holiday calendar (CMP-024).

A working day is a weekday in the company's `work_days` that is not a holiday of `HolidayCalendar.holidays_between`
(all three layers, so announced dates and company overrides count). No clock: every answer follows from the two
inputs. Fails closed (`CalendarSettingsError`):
- `unverified_holiday_rules`: the calendar has a rule with no source, or a query reaches a year before a rule's
  source covers it (`sourced_from`). A day the calendar cannot vouch for is never called a working day.
- `incomplete_holiday_rules`: a calendar whose rules leave out something that changes working days (the Saudi
  compensation day of Article 24 (II), spec section 7).
- `calendar_range`: a query outside the supported Hijri range (1945-12-05 to 2077-11-16).
- `calendar_mismatch`, `unclassified_weekday`: settings and calendar from different packs, or a weekday in neither
  `work_days` nor `weekend_days` (Q-608 is open, so it is not guessed) or in both.
These functions re-derive holidays from the pack version they are given: a closed period must keep the days it used
(spec section 7 open point), not call them again after a pack upgrade.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .holidays import HolidayCalendar, _hijri_span
from .settings import WEEKDAYS, CalendarSettingsError, CompanyCalendarSettings, _check_date

_CHUNK = 31  # days of holidays fetched per step
_SEARCH_MAX = 366  # consecutive non-working days before next/previous gives up (`no_working_day`)
# Calendars whose rules omit a working-day effect. sa.holidays: Article 24 (II) compensation day when an Eid or
# National Day falls on the weekly rest day (same source as the Saudi Eid rules; not computed, spec section 7).
_INCOMPLETE = {"sa.holidays"}  # every version, until the compensation day is computed


@dataclass(frozen=True)
class WorkingDayCalendar:
    settings: CompanyCalendarSettings
    holidays: HolidayCalendar

    def __post_init__(self) -> None:
        s, h = self.settings, self.holidays
        if (s.country_code, s.pack_id, s.pack_version) != (h.country_code, h.pack_id, h.pack_version):
            raise CalendarSettingsError("calendar_mismatch")
        if not s.work_days or set(s.work_days) & set(s.weekend_days) \
                or set(s.work_days) | set(s.weekend_days) != set(WEEKDAYS):
            raise CalendarSettingsError("unclassified_weekday")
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

    def is_working_day(self, day: date) -> bool:
        day = _check_date(day)
        return bool(self._working(day, day))

    def count_working_days(self, start: date, end: date) -> int:
        """Working days from `start` to `end`, both included."""
        start, end = _check_date(start), _check_date(end)
        if start > end:
            raise CalendarSettingsError("invalid_range")
        return len(self._working(start, end))

    def _step(self, day: date, n: int) -> date:
        """The `n`th working day after `day` (n > 0) or before it (n < 0); `day` itself is not counted. Each fetch is
        clamped to the days the calendar covers, so an answer just inside either end is still found."""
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
            found = self._working(lo, hi)
            if not forward:
                found.reverse()
            if left <= len(found):
                return found[left - 1]
            left -= len(found)
            idle = 0 if found else idle + (hi - lo).days + 1
            if idle >= _SEARCH_MAX:
                raise CalendarSettingsError("no_working_day")
            cursor = hi if forward else lo

    def next_working_day(self, day: date) -> date:
        """First working day after `day`."""
        return self._step(_check_date(day), 1)

    def previous_working_day(self, day: date) -> date:
        """Last working day before `day`."""
        return self._step(_check_date(day), -1)

    def add_working_days(self, day: date, n: int) -> date:
        """`n` working days after `day` (before it when `n` is negative); `day` is not counted, so it need not be a
        working day. `n` == 0 is refused (`invalid_count`): roll to a working day with next or previous instead."""
        day = _check_date(day)
        if type(n) is not int or n == 0:
            raise CalendarSettingsError("invalid_count")
        return self._step(day, n)
