"""Tests for company time zones (CMP-026). The expected offsets and dates below are what the IANA database says.

Egypt (Law 24 of 2023): clocks go forward at 00:00 on the last Friday of April, so 00:00 to 00:59 does not
happen; they go back at 24:00 on the last Thursday of October, so 23:00 to 23:59 happens twice. A tz database
older than the 2023 rule fails these tests, which is intended.
"""

from __future__ import annotations

import ast
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import unittest
from zoneinfo import ZoneInfo

from components.compliance.company_calendar import (
    CalendarSettingsError,
    business_date,
    company_zone,
    resolve_calendar_settings,
    to_local,
    to_utc,
)

PACKS_DIR = Path(__file__).resolve().parents[2] / "country_pack" / "packs"
CAIRO = "Africa/Cairo"
NO_DST = {"Asia/Riyadh": 3, "Asia/Dubai": 4, "Asia/Qatar": 3}  # zone: hours ahead of UTC

# (last Friday of April, last Thursday of October)
CAIRO_TRANSITIONS = (
    # The first year of the law; its autumn date is the date of the Cabinet page (TestCabinetPageVector).
    (date(2023, 4, 28), date(2023, 10, 26)),
    (date(2024, 4, 26), date(2024, 10, 31)),
    (date(2025, 4, 25), date(2025, 10, 30)),
    (date(2026, 4, 24), date(2026, 10, 29)),
    (date(2027, 4, 30), date(2027, 10, 28)),
)


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=timezone.utc)


def wall(day: date, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, second)


def hours_ahead(instant: datetime, zone: str) -> float:
    return to_local(instant, zone).utcoffset() / timedelta(hours=1)


class Refusals(unittest.TestCase):
    def assert_refused(self, code: str, fn, *args, **kwargs) -> None:
        with self.assertRaises(CalendarSettingsError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)


class TestCompanyZone(Refusals):
    def test_the_four_markets_resolve(self) -> None:
        for name in (CAIRO, *NO_DST):
            with self.subTest(name=name):
                self.assertEqual(company_zone(name), ZoneInfo(name))

    def test_invalid_zone_refused_everywhere(self) -> None:
        bad = (
            "Mars/Olympus", "", " ", "Africa", "africa/cairo", "Africa/Cairo ", "+03:00", "../etc/passwd",
            "/usr/share/zoneinfo/Africa/Cairo", "Africa/Cairo\x00", "a" * 300, None, 3, b"Africa/Cairo",
            ["Africa/Cairo"], "posix/Africa/Cairo", "right/Africa/Cairo",
        )
        for name in bad:
            with self.subTest(name=name):
                self.assert_refused("invalid_timezone", company_zone, name)
                self.assert_refused("invalid_timezone", to_local, utc(2026, 1, 1), name)
                self.assert_refused("invalid_timezone", business_date, utc(2026, 1, 1), name)
                self.assert_refused("invalid_timezone", to_utc, datetime(2026, 1, 1), name)

    def test_server_dependent_and_placeholder_names_refused(self) -> None:
        # zoneinfo itself can load these where the system ships them; `localtime` would follow the server's setting.
        for name in ("localtime", "posixrules", "Factory"):
            with self.subTest(name=name):
                self.assert_refused("invalid_timezone", company_zone, name)

    def test_company_setting_and_override_drive_the_conversion(self) -> None:
        instant = utc(2026, 1, 15, 21, 30)
        default = resolve_calendar_settings("EG", PACKS_DIR, version="0.1.0", environment="test")
        moved = resolve_calendar_settings(
            "EG", PACKS_DIR, {"timezone": "Asia/Dubai"}, version="0.1.0", environment="test")
        self.assertEqual(business_date(instant, default.timezone), date(2026, 1, 15))  # 23:30 in Cairo
        self.assertEqual(business_date(instant, moved.timezone), date(2026, 1, 16))  # 01:30 in Dubai

    def test_every_shipped_pack_zone_is_accepted(self) -> None:
        for country in ("SA", "AE", "EG", "QA"):
            with self.subTest(country=country):
                s = resolve_calendar_settings(country, PACKS_DIR, version="0.1.0", environment="test")
                self.assertEqual(company_zone(s.timezone).key, s.timezone)


class TestInstants(Refusals):
    def test_naive_datetime_refused(self) -> None:
        for fn in (to_local, business_date):
            with self.subTest(fn=fn.__name__):
                self.assert_refused("naive_datetime", fn, datetime(2026, 1, 1, 12), CAIRO)

    def test_aware_but_not_utc_refused(self) -> None:
        # Includes a Cairo wall time that never happened: it must not slip in as if it were a stored instant.
        for value in (datetime(2026, 1, 1, 12, tzinfo=timezone(timedelta(hours=3))),
                      datetime(2026, 4, 24, 0, 30, tzinfo=ZoneInfo(CAIRO))):
            with self.subTest(value=value):
                self.assert_refused("not_utc", to_local, value, CAIRO)
                self.assert_refused("not_utc", business_date, value, CAIRO)

    def test_zero_offset_zone_object_is_accepted_as_utc(self) -> None:
        instant = datetime(2026, 1, 1, 12, tzinfo=ZoneInfo("UTC"))
        self.assertEqual(to_local(instant, CAIRO).hour, 14)

    def test_zones_that_are_utc_all_year_are_accepted(self) -> None:
        for tz in (timezone.utc, timezone(timedelta(0), "Z"), ZoneInfo("UTC"), ZoneInfo("Etc/UTC")):
            with self.subTest(tz=tz):
                self.assertEqual(to_local(datetime(2026, 1, 1, 12, tzinfo=tz), CAIRO).hour, 14)

    def test_zone_at_zero_offset_only_on_that_date_refused(self) -> None:
        # Europe/London is at zero offset in winter only, so the season of a caller's value must not decide;
        # Africa/Abidjan is at zero offset today but is a place's zone, not UTC.
        for value in (datetime(2026, 1, 15, 12, tzinfo=ZoneInfo("Europe/London")),
                      datetime(2026, 7, 15, 12, tzinfo=ZoneInfo("Europe/London")),
                      datetime(2026, 1, 15, 12, tzinfo=ZoneInfo("Africa/Abidjan"))):
            with self.subTest(value=value):
                self.assert_refused("not_utc", to_local, value, CAIRO)
                self.assert_refused("not_utc", business_date, value, CAIRO)

    def test_dates_strings_and_none_refused(self) -> None:
        for value in (date(2026, 1, 1), "2026-01-01T00:00:00Z", 0, None):
            with self.subTest(value=value):
                self.assert_refused("invalid_datetime", to_local, value, CAIRO)
                self.assert_refused("invalid_datetime", business_date, value, CAIRO)

    def test_display_keeps_the_same_instant(self) -> None:
        instant = utc(2026, 7, 1, 9, 15)
        local = to_local(instant, CAIRO)
        self.assertEqual(local.replace(tzinfo=None), datetime(2026, 7, 1, 12, 15))
        self.assertEqual(local, instant)

    def test_past_the_representable_range_fails_closed(self) -> None:
        self.assert_refused("calendar_range", to_local, datetime.max.replace(tzinfo=timezone.utc), "Asia/Riyadh")
        self.assert_refused("calendar_range", to_utc, datetime.min, "Asia/Riyadh")


class TestCairoSpringForward(Refusals):
    def test_offset_changes_at_local_midnight(self) -> None:
        for friday, _ in CAIRO_TRANSITIONS:
            with self.subTest(friday=friday):
                change = wall(friday - timedelta(days=1), 22).replace(tzinfo=timezone.utc)  # 00:00 at UTC+2
                before, after = to_local(change - timedelta(seconds=1), CAIRO), to_local(change, CAIRO)
                self.assertEqual(before.replace(tzinfo=None), wall(friday - timedelta(days=1), 23, 59, 59))
                self.assertEqual(after.replace(tzinfo=None), wall(friday, 1))
                self.assertEqual(hours_ahead(change - timedelta(seconds=1), CAIRO), 2)
                self.assertEqual(hours_ahead(change, CAIRO), 3)

    def test_business_date_turns_over_at_the_transition(self) -> None:
        # Local midnight does not exist that night; the Friday starts at 01:00.
        self.assertEqual(business_date(utc(2026, 4, 23, 21, 59, 59), CAIRO), date(2026, 4, 23))
        self.assertEqual(business_date(utc(2026, 4, 23, 22, 0), CAIRO), date(2026, 4, 24))

    def test_skipped_hour_refused_whatever_the_caller_chooses(self) -> None:
        for friday, _ in CAIRO_TRANSITIONS:
            for skipped in (wall(friday, 0), wall(friday, 0, 30), wall(friday, 0, 59, 59)):
                for choice in (None, "earlier", "later"):
                    with self.subTest(skipped=skipped, choice=choice):
                        self.assert_refused("nonexistent_local_time", to_utc, skipped, CAIRO, repeated=choice)

    def test_either_side_of_the_skipped_hour(self) -> None:
        self.assertEqual(to_utc(datetime(2026, 4, 23, 23, 59, 59), CAIRO), utc(2026, 4, 23, 21, 59, 59))
        self.assertEqual(to_utc(datetime(2026, 4, 24, 1, 0), CAIRO), utc(2026, 4, 23, 22, 0))

    def test_midday_on_both_sides_of_the_transition_day(self) -> None:
        self.assertEqual(to_utc(datetime(2026, 4, 23, 12), CAIRO), utc(2026, 4, 23, 10))
        self.assertEqual(to_utc(datetime(2026, 4, 24, 12), CAIRO), utc(2026, 4, 24, 9))
        self.assertEqual(to_utc(datetime(2026, 4, 25, 12), CAIRO), utc(2026, 4, 25, 9))


class TestCairoFallBack(Refusals):
    def test_repeated_hour_needs_a_choice(self) -> None:
        for _, thursday in CAIRO_TRANSITIONS:
            for repeated in (wall(thursday, 23), wall(thursday, 23, 30), wall(thursday, 23, 59, 59)):
                with self.subTest(repeated=repeated):
                    self.assert_refused("ambiguous_local_time", to_utc, repeated, CAIRO)
                    earlier = to_utc(repeated, CAIRO, repeated="earlier")
                    later = to_utc(repeated, CAIRO, repeated="later")
                    self.assertEqual(later - earlier, timedelta(hours=1))
                    self.assertEqual(earlier, (repeated - timedelta(hours=3)).replace(tzinfo=timezone.utc))
                    for instant in (earlier, later):
                        self.assertEqual(to_local(instant, CAIRO).replace(tzinfo=None), repeated)

    def test_the_fold_attribute_of_the_input_does_not_choose(self) -> None:
        for fold in (0, 1):
            with self.subTest(fold=fold):
                self.assert_refused("ambiguous_local_time", to_utc, datetime(2026, 10, 29, 23, 30, fold=fold), CAIRO)

    def test_either_side_of_the_repeated_hour_is_unambiguous(self) -> None:
        self.assertEqual(to_utc(datetime(2026, 10, 29, 22, 59, 59), CAIRO), utc(2026, 10, 29, 19, 59, 59))
        self.assertEqual(to_utc(datetime(2026, 10, 30, 0, 0), CAIRO), utc(2026, 10, 29, 22, 0))

    def test_business_date_stays_on_thursday_through_the_repeated_hour(self) -> None:
        # 21:00 UTC would already be Friday on summer time; the clocks went back, so it is Thursday 23:00 again.
        self.assertEqual(business_date(utc(2026, 10, 29, 20, 59, 59), CAIRO), date(2026, 10, 29))
        self.assertEqual(business_date(utc(2026, 10, 29, 21, 0), CAIRO), date(2026, 10, 29))
        self.assertEqual(business_date(utc(2026, 10, 29, 21, 59, 59), CAIRO), date(2026, 10, 29))
        self.assertEqual(business_date(utc(2026, 10, 29, 22, 0), CAIRO), date(2026, 10, 30))

    def test_midday_on_both_sides_of_the_transition_day(self) -> None:
        self.assertEqual(to_utc(datetime(2026, 10, 29, 12), CAIRO), utc(2026, 10, 29, 9))
        self.assertEqual(to_utc(datetime(2026, 10, 30, 12), CAIRO), utc(2026, 10, 30, 10))

    def test_midnight_edge_follows_the_season(self) -> None:
        # Same UTC clock time, different business date in winter and summer.
        self.assertEqual(business_date(utc(2026, 1, 15, 21, 30), CAIRO), date(2026, 1, 15))
        self.assertEqual(business_date(utc(2026, 7, 15, 21, 30), CAIRO), date(2026, 7, 16))

    def test_year_before_the_law_has_no_summer_time(self) -> None:
        self.assertEqual(hours_ahead(utc(2022, 7, 15, 12), CAIRO), 2)


class TestCabinetPageVector(Refusals):
    """The Egyptian Cabinet page dated Thursday 2023-10-26 says winter time starts from midnight that night, with
    the clock put back 60 minutes (https://www.cabinet.gov.eg/News/Details/72013, accessed 2026-12-10).

    The page gives the day and the size of the change. The UTC instants and clock times below are derived from
    it and the IANA database (which puts that midnight at 24:00 local); they are not values the page states.
    """

    def test_clock_goes_back_sixty_minutes_at_the_end_of_that_thursday(self) -> None:
        before, after = to_local(utc(2023, 10, 26, 20, 59, 59), CAIRO), to_local(utc(2023, 10, 26, 21), CAIRO)
        self.assertEqual(before.replace(tzinfo=None), datetime(2023, 10, 26, 23, 59, 59))
        self.assertEqual(after.replace(tzinfo=None), datetime(2023, 10, 26, 23, 0))
        self.assertEqual(before.utcoffset() - after.utcoffset(), timedelta(minutes=60))

    def test_the_last_hour_of_that_thursday_happens_twice(self) -> None:
        self.assert_refused("ambiguous_local_time", to_utc, datetime(2023, 10, 26, 23, 30), CAIRO)
        self.assertEqual(to_utc(datetime(2023, 10, 26, 23, 30), CAIRO, repeated="earlier"),
                         utc(2023, 10, 26, 20, 30))
        self.assertEqual(to_utc(datetime(2023, 10, 26, 23, 30), CAIRO, repeated="later"),
                         utc(2023, 10, 26, 21, 30))
        self.assertEqual(business_date(utc(2023, 10, 26, 21, 59, 59), CAIRO), date(2023, 10, 26))
        self.assertEqual(business_date(utc(2023, 10, 26, 22), CAIRO), date(2023, 10, 27))


class TestZonesWithoutDaylightSaving(Refusals):
    def test_offset_is_the_same_all_year_including_cairo_transition_nights(self) -> None:
        days = [utc(2026, 1, 1) + timedelta(days=n) for n in range(365)]
        for zone, ahead in NO_DST.items():
            with self.subTest(zone=zone):
                self.assertEqual({hours_ahead(d, zone) for d in days}, {ahead})

    def test_business_date_turns_over_at_local_midnight(self) -> None:
        for zone, ahead in NO_DST.items():
            for day in (date(2026, 1, 1), date(2026, 4, 24), date(2026, 10, 30)):
                with self.subTest(zone=zone, day=day):
                    midnight = wall(day, 0).replace(tzinfo=timezone.utc) - timedelta(hours=ahead)
                    self.assertEqual(business_date(midnight, zone), day)
                    self.assertEqual(business_date(midnight - timedelta(seconds=1), zone), day - timedelta(days=1))

    def test_no_hour_is_skipped_or_repeated(self) -> None:
        for zone, ahead in NO_DST.items():
            for local in (datetime(2026, 4, 24, 0, 30), datetime(2026, 10, 29, 23, 30)):
                with self.subTest(zone=zone, local=local):
                    self.assertEqual(to_utc(local, zone), (local - timedelta(hours=ahead)).replace(tzinfo=timezone.utc))


class TestToUtc(Refusals):
    def test_aware_input_and_non_datetimes_refused(self) -> None:
        for value in (utc(2026, 1, 1), date(2026, 1, 1), "2026-01-01 00:00", None):
            with self.subTest(value=value):
                self.assert_refused("invalid_local_time", to_utc, value, CAIRO)

    def test_unknown_repeated_choice_refused(self) -> None:
        for choice in ("first", "", 0, 1, True):
            with self.subTest(choice=choice):
                self.assert_refused(
                    "invalid_repeated_choice", to_utc, datetime(2026, 1, 1, 12), CAIRO, repeated=choice)

    def test_result_is_utc(self) -> None:
        self.assertIs(to_utc(datetime(2026, 1, 1, 12), CAIRO).tzinfo, timezone.utc)

    def test_round_trip_every_quarter_hour_around_both_transitions(self) -> None:
        for zone in (CAIRO, *NO_DST):
            for start in (utc(2026, 4, 23), utc(2026, 10, 29)):
                for step in range(2 * 24 * 4):
                    instant = start + timedelta(minutes=15 * step)
                    local = to_local(instant, zone)
                    back = to_utc(local.replace(tzinfo=None), zone, repeated="later" if local.fold else "earlier")
                    self.assertEqual(back, instant, (zone, instant))


class TestNoHandCodedOffsets(unittest.TestCase):
    def test_module_has_no_offset_or_date_constants(self) -> None:
        source = (Path(__file__).resolve().parents[1] / "timezones.py").read_text(encoding="utf-8")
        numbers = {n.value for n in ast.walk(ast.parse(source))
                   if isinstance(n, ast.Constant) and type(n.value) in (int, float)}
        self.assertLessEqual(numbers, {0, 1})


if __name__ == "__main__":
    unittest.main()
