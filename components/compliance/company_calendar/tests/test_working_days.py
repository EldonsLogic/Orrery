"""Tests for working days (CMP-024). Holiday dates come from the shipped rule tables and the pinned Umm al-Qura
tables; the announcement and company overrides here are synthetic test data."""

from __future__ import annotations

import copy
import dataclasses
from datetime import date, datetime, timedelta
from pathlib import Path
import unittest

from components.compliance.company_calendar import (
    CalendarSettingsError,
    HolidayOverride,
    WorkingDayCalendar,
    holiday_calendar_from_pack,
    resolve_calendar_settings,
)
from components.compliance.country_pack import resolve_country_pack

PACKS_DIR = Path(__file__).resolve().parents[2] / "country_pack" / "packs"
D = date.fromisoformat


def calendar(country: str, overrides=None, announced=None):
    p = copy.deepcopy(resolve_country_pack(country, PACKS_DIR, None, version="0.1.0", environment="test"))
    if overrides is not None:
        p["locale"]["holidays"]["overrides"] = overrides
    if announced is not None:
        p["locale"]["holidays"]["announcedDates"] = announced
    return holiday_calendar_from_pack(p)


def settings(country: str):
    return resolve_calendar_settings(country, PACKS_DIR, None, version="0.1.0", environment="test")


def working(country: str, **kw) -> WorkingDayCalendar:
    return WorkingDayCalendar(settings(country), calendar(country, **kw))


def sourced_only(country: str) -> WorkingDayCalendar:
    """The country's week with only its sourced holiday rules, under a test calendar id: exercises the logic on a
    Fri-Sat week. Not a shipped calendar (Saudi National Day, Founding Day and compensation days are left out)."""
    cal = calendar(country)
    cal = dataclasses.replace(cal, calendar_id="test.holidays",
                              rules=tuple(r for r in cal.rules if r.source != "UNVERIFIED"))
    return WorkingDayCalendar(settings(country), cal)


class Refusals(unittest.TestCase):
    def code(self, expected: str, fn, *args) -> None:
        with self.assertRaises(CalendarSettingsError) as ctx:
            fn(*args)
        self.assertEqual(ctx.exception.code, expected)

    def test_unverified_or_incomplete_calendars_refuse(self):
        self.code("incomplete_holiday_rules", working, "SA")  # Article 24 (II) compensation days not computed
        later = dataclasses.replace(calendar("SA"), calendar_version="0.2.0")  # any version, until computed
        self.code("incomplete_holiday_rules", WorkingDayCalendar, settings("SA"), later)
        self.code("unverified_holiday_rules", working, "EG")
        self.code("unverified_holiday_rules", working, "QA")
        cal = dataclasses.replace(calendar("SA"), calendar_id="test.holidays")  # Founding and National Day
        self.code("unverified_holiday_rules", WorkingDayCalendar, settings("SA"), cal)

    def test_before_the_source_covers_refuses(self):
        ae = working("AE")  # u.ae source labelled from 2025
        self.code("unverified_holiday_rules", ae.is_working_day, D("2024-12-31"))
        self.code("unverified_holiday_rules", ae.count_working_days, D("2024-12-30"), D("2025-01-03"))
        self.code("unverified_holiday_rules", ae.previous_working_day, D("2025-01-01"))
        self.code("unverified_holiday_rules", ae.add_working_days, D("2025-01-06"), -3)  # 01-01 is New Year
        self.assertTrue(ae.is_working_day(D("2025-01-02")))
        self.assertEqual(ae.previous_working_day(D("2025-01-03")), D("2025-01-02"))  # fetch clamped at 2025-01-01
        self.assertEqual(ae.add_working_days(D("2025-01-06"), -2), D("2025-01-02"))
        sa = sourced_only("SA")  # Saudi Eids sourced from 2020
        self.code("unverified_holiday_rules", sa.is_working_day, D("2019-12-31"))
        self.assertTrue(sa.is_working_day(D("2020-01-01")))

    def test_uncovered_range_refuses(self):
        ae = working("AE")
        self.code("calendar_range", ae.is_working_day, D("2077-11-17"))
        self.code("calendar_range", ae.next_working_day, D("2077-11-16"))
        self.assertEqual(ae.next_working_day(D("2077-11-15")), D("2077-11-16"))  # fetch clamped at the last day
        self.code("calendar_range", ae.add_working_days, D("2077-11-15"), 2)
        self.code("calendar_range", ae.add_working_days, D("2077-10-01"), 60)
        self.code("calendar_range", ae.count_working_days, D("2077-11-01"), D("2077-11-30"))
        self.assertTrue(ae.is_working_day(D("2077-11-16")))  # Tuesday, last supported day
        eg = WorkingDayCalendar(settings("EG"), dataclasses.replace(calendar("EG"), rules=()))  # no source floor
        self.code("calendar_range", eg.previous_working_day, D("1945-12-05"))
        self.assertEqual(eg.previous_working_day(D("1945-12-07")), D("1945-12-06"))  # Friday back to Thursday

    def test_mismatch_and_unclassified_week(self):
        self.code("calendar_mismatch", WorkingDayCalendar, settings("AE"), calendar("EG"))
        bumped = dataclasses.replace(calendar("AE"), pack_version="0.1.1")
        self.code("calendar_mismatch", WorkingDayCalendar, settings("AE"), bumped)
        five = dataclasses.replace(settings("AE"), work_days=("mon", "tue", "wed", "thu"))  # Friday in neither list
        self.code("unclassified_weekday", WorkingDayCalendar, five, calendar("AE"))
        both = dataclasses.replace(settings("AE"), work_days=("mon", "tue", "wed", "thu", "fri", "sat"))
        self.code("unclassified_weekday", WorkingDayCalendar, both, calendar("AE"))  # Saturday in both lists
        none = dataclasses.replace(settings("AE"), work_days=())
        self.code("unclassified_weekday", WorkingDayCalendar, none, calendar("AE"))

    def test_no_working_day_within_a_year_refuses(self):
        mondays = dataclasses.replace(settings("AE"), work_days=("mon",),
                                      weekend_days=("tue", "wed", "thu", "fri", "sat", "sun"))
        base = calendar("AE")
        taken = {h.day for h in base.holidays_between(D("2027-01-01"), D("2028-03-31"))}
        adds = tuple(HolidayOverride("add", d, None, (("ar", "x"), ("en", "x")), "synthetic")
                     for d in (D("2027-01-04") + timedelta(weeks=i) for i in range(60)) if d not in taken)
        ae = WorkingDayCalendar(mondays, dataclasses.replace(base, overrides=adds))  # every Monday off to 2028-02-21
        self.code("no_working_day", ae.next_working_day, D("2027-01-01"))
        self.assertEqual(ae.next_working_day(D("2028-02-01")), D("2028-03-06"))  # 02-28 is Eid al-Fitr 1449

    def test_bad_arguments(self):
        ae = working("AE")
        for bad in ("2027-01-04", datetime(2027, 1, 4), None):
            self.code("invalid_date", ae.is_working_day, bad)
            self.code("invalid_date", ae.next_working_day, bad)
        self.code("invalid_range", ae.count_working_days, D("2027-01-05"), D("2027-01-04"))
        for bad in (0, True, 1.0, "1", None):
            self.code("invalid_count", ae.add_working_days, D("2027-01-04"), bad)


class WorkingDays(unittest.TestCase):
    def test_weekend_per_country(self):
        ae, sa = working("AE"), sourced_only("SA")  # Sat-Sun and Fri-Sat
        for day, ae_works, sa_works in (("2027-04-02", True, False),  # Friday
                                        ("2027-04-03", False, False),  # Saturday
                                        ("2027-04-04", False, True)):  # Sunday
            self.assertEqual(ae.is_working_day(D(day)), ae_works, day)
            self.assertEqual(sa.is_working_day(D(day)), sa_works, day)
        self.assertEqual(ae.next_working_day(D("2027-04-02")), D("2027-04-05"))
        self.assertEqual(sa.next_working_day(D("2027-04-01")), D("2027-04-04"))
        self.assertEqual(sa.previous_working_day(D("2027-04-04")), D("2027-04-01"))
        eg = WorkingDayCalendar(settings("EG"), dataclasses.replace(calendar("EG"), rules=()))  # week only
        self.assertEqual(eg.count_working_days(D("2027-04-01"), D("2027-04-07")), 5)

    def test_holidays_subtracted(self):
        ae, sa = working("AE"), sourced_only("SA")
        # Eid al-Fitr 1448: AE Tue 03-09 to Thu 03-11, SA Tue 03-09 to Fri 03-12 (pinned tables)
        self.assertEqual(ae.count_working_days(D("2027-03-08"), D("2027-03-12")), 2)
        self.assertEqual(sa.count_working_days(D("2027-03-07"), D("2027-03-13")), 2)
        self.assertEqual(ae.next_working_day(D("2027-03-08")), D("2027-03-12"))
        self.assertEqual(sa.next_working_day(D("2027-03-08")), D("2027-03-14"))
        self.assertEqual(ae.add_working_days(D("2027-03-05"), 2), D("2027-03-12"))
        self.assertEqual(ae.add_working_days(D("2027-03-12"), -2), D("2027-03-05"))

    def test_holiday_on_a_weekend_is_not_moved(self):
        ae = working("AE")  # u.ae: no holiday moves off a weekend; New Year 2028 is a Saturday
        self.assertEqual(ae.count_working_days(D("2027-12-27"), D("2028-01-02")), 5)
        self.assertTrue(ae.is_working_day(D("2028-01-03")))
        # Arafat Day 1448 is a Saturday and Eid al-Adha starts on a Sunday: only Mon 05-17 and Tue 05-18 drop
        self.assertEqual(ae.count_working_days(D("2027-05-15"), D("2027-05-21")), 3)

    def test_year_boundary(self):
        ae = working("AE")  # New Year 2027 is a Friday, a working weekday in the UAE
        self.assertFalse(ae.is_working_day(D("2027-01-01")))
        self.assertEqual(ae.next_working_day(D("2026-12-31")), D("2027-01-04"))
        self.assertEqual(ae.previous_working_day(D("2027-01-04")), D("2026-12-31"))
        self.assertEqual(ae.count_working_days(D("2026-12-28"), D("2027-01-08")), 9)
        self.assertEqual(ae.add_working_days(D("2027-12-30"), 2), D("2028-01-03"))
        self.assertEqual(ae.add_working_days(D("2028-01-03"), -2), D("2027-12-30"))

    def test_long_steps_cross_chunks(self):
        ae = working("AE")
        self.assertEqual(ae.add_working_days(D("2026-12-31"), 250),
                         ae.add_working_days(ae.add_working_days(D("2026-12-31"), 100), 150))
        end = ae.add_working_days(D("2026-12-31"), 250)
        self.assertEqual(ae.count_working_days(D("2027-01-01"), end), 250)
        self.assertEqual(ae.add_working_days(end, -250), D("2026-12-31"))
        self.assertEqual(ae.count_working_days(D("2027-01-01"), D("2027-12-31")),
                         261 - 8)  # 261 weekdays; holidays on weekdays: 01-01, Fitr 3, Adha 2, 12-02 and 12-03

    def test_company_override_moves_a_holiday(self):
        moved = working("AE", overrides=[{"action": "move", "date": "2026-12-03", "movedTo": "2026-12-07"}])
        self.assertTrue(moved.is_working_day(D("2026-12-03")))
        self.assertFalse(moved.is_working_day(D("2026-12-07")))
        self.assertEqual(moved.next_working_day(D("2026-12-01")), D("2026-12-03"))
        self.assertEqual(moved.count_working_days(D("2026-11-30"), D("2026-12-11")), 8)
        removed = working("AE", overrides=[{"action": "remove", "date": "2027-01-01"}])
        self.assertTrue(removed.is_working_day(D("2027-01-01")))

    def test_announced_moon_sighting_moves_a_holiday(self):
        entry = {"holidayId": "eid_al_fitr", "occurrenceYear": 1448, "dates": ["2027-03-10", "2027-03-11",
                 "2027-03-12"], "announcedOn": "2027-03-08", "sourceUrl": "https://example.test/announcement",
                 "accessed": "2027-03-08"}  # synthetic: one day later than computed
        ae = working("AE", announced=[entry])
        self.assertTrue(ae.is_working_day(D("2027-03-09")))
        self.assertFalse(ae.is_working_day(D("2027-03-12")))
        self.assertEqual(ae.next_working_day(D("2027-03-09")), D("2027-03-15"))


if __name__ == "__main__":
    unittest.main()
