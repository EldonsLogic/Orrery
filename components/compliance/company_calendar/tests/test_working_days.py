"""Tests for working days (CMP-024). Holiday dates come from the shipped rule tables and the pinned Umm al-Qura
tables; the announcement and company overrides here are synthetic test data."""

from __future__ import annotations

import copy
import dataclasses
from datetime import date, datetime, timedelta
from pathlib import Path
import unittest
from unittest import mock

from components.compliance.company_calendar import (
    ANNOUNCEMENT_MARGIN_DAYS,
    CalendarSettingsError,
    HolidayOverride,
    WorkingDayCalendar,
    holiday_calendar_from_pack,
    resolve_calendar_settings,
)
from components.compliance.country_pack import OverrideRejectedError, resolve_country_pack

PACKS_DIR = Path(__file__).resolve().parents[2] / "country_pack" / "packs"
D = date.fromisoformat


def calendar(country: str, overrides=None, announced=None):
    p = copy.deepcopy(resolve_country_pack(country, PACKS_DIR, None, version="0.1.0", environment="test"))
    if overrides is not None:
        p["locale"]["holidays"]["overrides"] = overrides
    if announced is not None:
        p["locale"]["holidays"]["announcedDates"] = announced
    return holiday_calendar_from_pack(p)


# The company's own week, set explicitly (the pack's week is UNVERIFIED, so working days refuse without it): the
# pack default of each test country, written as a company override.
WEEKS = {"AE": (["sat", "sun"], ["mon", "tue", "wed", "thu", "fri"]),
         "SA": (["fri", "sat"], ["sun", "mon", "tue", "wed", "thu"]),
         "EG": (["fri", "sat"], ["sun", "mon", "tue", "wed", "thu"]),
         "QA": (["fri", "sat"], ["sun", "mon", "tue", "wed", "thu"])}


def company_week(country: str) -> dict:
    weekend, work = WEEKS[country]
    return {"week": {"weekendDays": weekend}, "workingTime": {"workDays": work}}


def settings(country: str, company_locale=None):
    """The country's settings with the company week set explicitly; pass `company_locale` to replace that."""
    return resolve_calendar_settings(country, PACKS_DIR, company_week(country) if company_locale is None
                                     else company_locale, version="0.1.0", environment="test")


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
        self.assertTrue(ae.is_working_day(D("2025-01-02")).value)
        self.assertEqual(ae.previous_working_day(D("2025-01-03")).value, D("2025-01-02"))  # fetch clamped at 2025-01-01
        self.assertEqual(ae.add_working_days(D("2025-01-06"), -2).value, D("2025-01-02"))
        sa = sourced_only("SA")  # Saudi Eids sourced from 2020
        self.code("unverified_holiday_rules", sa.is_working_day, D("2019-12-31"))
        self.assertTrue(sa.is_working_day(D("2020-01-01")).value)

    def test_uncovered_range_refuses(self):
        ae = working("AE")
        self.code("calendar_range", ae.is_working_day, D("2077-11-17"))
        self.code("calendar_range", ae.next_working_day, D("2077-11-16"))
        self.assertEqual(ae.next_working_day(D("2077-11-15")).value, D("2077-11-16"))  # fetch clamped at the last day
        self.code("calendar_range", ae.add_working_days, D("2077-11-15"), 2)
        self.code("calendar_range", ae.add_working_days, D("2077-10-01"), 60)
        self.code("calendar_range", ae.count_working_days, D("2077-11-01"), D("2077-11-30"))
        self.assertTrue(ae.is_working_day(D("2077-11-16")).value)  # Tuesday, last supported day
        eg = WorkingDayCalendar(settings("EG"), dataclasses.replace(calendar("EG"), rules=()))  # no source floor
        self.code("calendar_range", eg.previous_working_day, D("1945-12-05"))
        self.assertEqual(eg.previous_working_day(D("1945-12-07")).value, D("1945-12-06"))  # Friday back to Thursday

    def test_unconfirmed_week_refuses(self):
        cal = calendar("AE")
        for locale in (None, {}, {"week": {"weekendDays": ["sat", "sun"]}},  # no week, or only half of it
                       {"workingTime": {"workDays": ["mon", "tue", "wed", "thu", "fri"]}},
                       {"week": {"startDay": "mon"}, "workingTime": {"hours": {"from": "08:00", "to": "16:00"}}}):
            unset = resolve_calendar_settings("AE", PACKS_DIR, locale, version="0.1.0", environment="test")
            self.code("unconfirmed_week", WorkingDayCalendar, unset, cal)
        WorkingDayCalendar(settings("AE"), cal)  # both paths set by the company: accepted
        self.assertEqual(settings("AE").applied_overrides, ("week.weekendDays", "workingTime.workDays"))

    def test_dotted_week_keys_refuse(self):
        # A dotted key was listed as applied but left the pack's week in effect (#815 review, Medium 1). The pack
        # framework may refuse it first, with its own error class and the same code.
        for locale in ({"week.weekendDays": ["fri"], "workingTime.workDays": ["mon"]},
                       {"week": {"weekendDays": ["sat", "sun"]}, "workingTime.workDays": ["mon"]},
                       {"week.weekendDays": ["fri"],
                        "workingTime": {"workDays": ["mon", "tue", "wed", "thu", "fri"]}}):
            with self.subTest(locale=locale):
                with self.assertRaises((CalendarSettingsError, OverrideRejectedError)) as ctx:
                    settings("AE", locale)
                self.assertEqual(getattr(ctx.exception, "code", None), "invalid_locale_keys")

    def test_merged_locale_with_a_dotted_key_refuses(self):
        # This module's own check, whatever the framework refuses: a resolved pack that carries a dotted key.
        pack = resolve_country_pack("AE", PACKS_DIR, company_week("AE"), version="0.1.0", environment="test")
        target = "components.compliance.company_calendar.settings.resolve_country_pack"
        with mock.patch(target, return_value=pack):
            self.assertEqual(settings("AE").work_days, tuple(WEEKS["AE"][1]))  # without the key: accepted
        for key in ("week.weekendDays", "workingTime.workDays", "timezone.x"):
            bad = copy.deepcopy(pack)
            bad["locale"][key] = ["fri"]
            with self.subTest(key=key), mock.patch(target, return_value=bad):
                self.code("invalid_locale_keys", settings, "AE")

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
        self.assertEqual(ae.next_working_day(D("2028-02-01")).value, D("2028-03-06"))  # 02-28 is Eid al-Fitr 1449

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
            self.assertEqual(ae.is_working_day(D(day)).value, ae_works, day)
            self.assertEqual(sa.is_working_day(D(day)).value, sa_works, day)
        self.assertEqual(ae.next_working_day(D("2027-04-02")).value, D("2027-04-05"))
        self.assertEqual(sa.next_working_day(D("2027-04-01")).value, D("2027-04-04"))
        self.assertEqual(sa.previous_working_day(D("2027-04-04")).value, D("2027-04-01"))
        eg = WorkingDayCalendar(settings("EG"), dataclasses.replace(calendar("EG"), rules=()))  # week only
        self.assertEqual(eg.count_working_days(D("2027-04-01"), D("2027-04-07")).value, 5)

    def test_holidays_subtracted(self):
        ae, sa = working("AE"), sourced_only("SA")
        # Eid al-Fitr 1448: AE Tue 03-09 to Thu 03-11, SA Tue 03-09 to Fri 03-12 (pinned tables)
        self.assertEqual(ae.count_working_days(D("2027-03-08"), D("2027-03-12")).value, 2)
        self.assertEqual(sa.count_working_days(D("2027-03-07"), D("2027-03-13")).value, 2)
        self.assertEqual(ae.next_working_day(D("2027-03-08")).value, D("2027-03-12"))
        self.assertEqual(sa.next_working_day(D("2027-03-08")).value, D("2027-03-14"))
        self.assertEqual(ae.add_working_days(D("2027-03-05"), 2).value, D("2027-03-12"))
        self.assertEqual(ae.add_working_days(D("2027-03-12"), -2).value, D("2027-03-05"))

    def test_holiday_on_a_weekend_is_not_moved(self):
        ae = working("AE")  # u.ae: no holiday moves off a weekend; New Year 2028 is a Saturday
        self.assertEqual(ae.count_working_days(D("2027-12-27"), D("2028-01-02")).value, 5)
        self.assertTrue(ae.is_working_day(D("2028-01-03")).value)
        # Arafat Day 1448 is a Saturday and Eid al-Adha starts on a Sunday: only Mon 05-17 and Tue 05-18 drop
        self.assertEqual(ae.count_working_days(D("2027-05-15"), D("2027-05-21")).value, 3)

    def test_year_boundary(self):
        ae = working("AE")  # New Year 2027 is a Friday, a working weekday in the UAE
        self.assertFalse(ae.is_working_day(D("2027-01-01")).value)
        self.assertEqual(ae.next_working_day(D("2026-12-31")).value, D("2027-01-04"))
        self.assertEqual(ae.previous_working_day(D("2027-01-04")).value, D("2026-12-31"))
        self.assertEqual(ae.count_working_days(D("2026-12-28"), D("2027-01-08")).value, 9)
        self.assertEqual(ae.add_working_days(D("2027-12-30"), 2).value, D("2028-01-03"))
        self.assertEqual(ae.add_working_days(D("2028-01-03"), -2).value, D("2027-12-30"))

    def test_long_steps_cross_chunks(self):
        ae = working("AE")
        self.assertEqual(ae.add_working_days(D("2026-12-31"), 250).value,
                         ae.add_working_days(ae.add_working_days(D("2026-12-31"), 100).value, 150).value)
        end = ae.add_working_days(D("2026-12-31"), 250).value
        self.assertEqual(ae.count_working_days(D("2027-01-01"), end).value, 250)
        self.assertEqual(ae.add_working_days(end, -250).value, D("2026-12-31"))
        self.assertEqual(ae.count_working_days(D("2027-01-01"), D("2027-12-31")).value,
                         261 - 8)  # 261 weekdays; holidays on weekdays: 01-01, Fitr 3, Adha 2, 12-02 and 12-03

    def test_company_override_moves_a_holiday(self):
        moved = working("AE", overrides=[{"action": "move", "date": "2026-12-03", "movedTo": "2026-12-07"}])
        self.assertTrue(moved.is_working_day(D("2026-12-03")).value)
        self.assertFalse(moved.is_working_day(D("2026-12-07")).value)
        self.assertEqual(moved.next_working_day(D("2026-12-01")).value, D("2026-12-03"))
        self.assertEqual(moved.count_working_days(D("2026-11-30"), D("2026-12-11")).value, 8)
        removed = working("AE", overrides=[{"action": "remove", "date": "2027-01-01"}])
        self.assertTrue(removed.is_working_day(D("2027-01-01")).value)

    def test_announced_moon_sighting_moves_a_holiday(self):
        entry = {"holidayId": "eid_al_fitr", "occurrenceYear": 1448, "dates": ["2027-03-10", "2027-03-11",
                 "2027-03-12"], "announcedOn": "2027-03-08", "sourceUrl": "https://example.test/announcement",
                 "accessed": "2027-03-08"}  # synthetic: one day later than computed
        ae = working("AE", announced=[entry])
        self.assertTrue(ae.is_working_day(D("2027-03-09")).value)
        self.assertFalse(ae.is_working_day(D("2027-03-12")).value)
        self.assertEqual(ae.next_working_day(D("2027-03-09")).value, D("2027-03-15"))


def synthetic_announcement(holiday_id: str, year: int, dates: list[str], announced_on: str) -> dict:
    """A pack `announcedDates` entry built in the test only; the URL is not a real source. The dates used below copy
    the #815 reviewer's reports (search-result titles, press reports): UNVERIFIED, test data, not pack data."""
    return {"holidayId": holiday_id, "occurrenceYear": year, "dates": dates, "announcedOn": announced_on,
            "sourceUrl": "https://example.test/announcement", "accessed": announced_on}


class Provisional(unittest.TestCase):
    """Review H1 (#815): an answer that rests on holiday dates the pack has no announcement for is provisional
    (partner decision 2 A). The 2025 days below are the review's table: the shipped UAE pack has no 2025
    announcements, so each answer must be marked, whatever the official dates turn out to be (the review's sources
    are search-result titles and press reports, not checked here)."""

    def ids(self, answer) -> set[tuple[str, int]]:
        return {(u.holiday_id, u.occurrence_year) for u in answer.unannounced}

    def test_review_table_days_are_provisional(self):
        ae = working("AE")
        for day, works, reason in (("2025-12-01", True, ("national_day", 2025)),  # Gregorian rule, ordinary day
                                   ("2025-12-03", False, ("national_day", 2025)),
                                   ("2025-09-05", True, ("prophet_birthday", 1447)),
                                   ("2025-09-04", False, ("prophet_birthday", 1447)),
                                   ("2025-06-27", True, ("islamic_new_year", 1447)),
                                   ("2025-06-26", False, ("islamic_new_year", 1447))):
            answer = ae.is_working_day(D(day))
            self.assertEqual(answer.value, works, day)  # today's computed answer, not a claim about the official one
            self.assertTrue(answer.provisional, day)
            self.assertIn(reason, self.ids(answer), day)
        nxt = ae.next_working_day(D("2025-11-28"))
        self.assertEqual(nxt.value, D("2025-12-01"))
        self.assertTrue(nxt.provisional)  # never a plain 2025-12-01
        self.assertEqual(self.ids(nxt), {("national_day", 2025)})
        self.assertEqual(nxt.unannounced[0].computed, (D("2025-12-02"), D("2025-12-03")))
        self.assertTrue(ae.count_working_days(D("2025-11-24"), D("2025-12-05")).provisional)
        self.assertTrue(ae.previous_working_day(D("2025-12-04")).provisional)
        self.assertTrue(ae.add_working_days(D("2025-11-28"), 3).provisional)

    def test_gregorian_rule_is_provisional_too(self):
        answer = working("AE").is_working_day(D("2026-01-02"))  # day after New Year 2026
        self.assertTrue(answer.value)
        self.assertEqual(self.ids(answer), {("new_year", 2026)})

    def test_margin_edges(self):
        ae = working("AE")  # National Day 2025 computed Tue 12-02 to Wed 12-03; no other rule near
        self.assertEqual(ANNOUNCEMENT_MARGIN_DAYS, 7)
        self.assertTrue(ae.is_working_day(D("2025-11-25")).provisional)  # 7 days before 12-02
        self.assertFalse(ae.is_working_day(D("2025-11-24")).provisional)  # 8 days before
        self.assertTrue(ae.is_working_day(D("2025-12-10")).provisional)  # 7 days after 12-03
        self.assertFalse(ae.is_working_day(D("2025-12-11")).provisional)

    def test_far_from_any_holiday_is_plain(self):
        ae = working("AE")
        self.assertEqual(ae.is_working_day(D("2025-10-15")), ae.is_working_day(D("2025-10-15")))
        plain = (ae.is_working_day(D("2025-10-15")), ae.count_working_days(D("2025-10-13"), D("2025-10-17")),
                 ae.next_working_day(D("2025-10-16")), ae.add_working_days(D("2025-10-13"), 4))
        self.assertEqual([a.value for a in plain], [True, 5, D("2025-10-17"), D("2025-10-17")])
        for answer in plain:
            self.assertFalse(answer.provisional)
            self.assertEqual(answer.unannounced, ())

    def test_step_rests_only_on_the_days_it_walked(self):
        ae = working("AE")  # the 31-day fetch reaches National Day 2025; the answer does not
        nxt = ae.next_working_day(D("2025-11-21"))  # Fri: walks Sat 11-22 to Mon 11-24
        self.assertEqual((nxt.value, nxt.provisional), (D("2025-11-24"), False))
        prev = ae.previous_working_day(D("2025-12-15"))  # Mon: walks back Sun 12-14 to Fri 12-12
        self.assertEqual((prev.value, prev.provisional), (D("2025-12-12"), False))

    def test_backward_walk_is_provisional(self):
        ae = working("AE")  # Mon 12-15 back five working days: Fri 12-12 down to Mon 12-08
        back = ae.add_working_days(D("2025-12-15"), -5)
        self.assertEqual(back.value, D("2025-12-08"))  # within 7 days of National Day 2025 (computed 12-02, 12-03)
        self.assertTrue(back.provisional)
        self.assertEqual(self.ids(back), {("national_day", 2025)})

    def test_backward_walk_rests_on_every_day_walked(self):
        ae = working("AE")  # Fri 12-12 back twelve working days, over National Day 2025, to Mon 11-24
        # Both ends of the walk are outside the 7-day margin of 12-02 and 12-03; only the days between are inside.
        for end in ("2025-12-12", "2025-12-11", "2025-11-24"):
            self.assertFalse(ae.is_working_day(D(end)).provisional, end)
        back = ae.add_working_days(D("2025-12-12"), -12)
        self.assertEqual((back.value, back.provisional), (D("2025-11-24"), True))
        self.assertEqual(self.ids(back), {("national_day", 2025)})

    def test_announced_occurrence_is_settled(self):
        national = synthetic_announcement("national_day", 2025, ["2025-12-01", "2025-12-02"], "2025-11-17")
        ae = working("AE", announced=[national])
        nxt = ae.next_working_day(D("2025-11-28"))
        self.assertEqual((nxt.value, nxt.provisional), (D("2025-12-03"), False))
        self.assertFalse(ae.is_working_day(D("2025-12-01")).value)
        prophet = synthetic_announcement("prophet_birthday", 1447, ["2025-09-05"], "2025-08-26")
        ae = working("AE", announced=[prophet])
        answer = ae.is_working_day(D("2025-09-04"))
        self.assertEqual((answer.value, answer.provisional), (True, False))

    def test_company_override_does_not_clear_the_marker(self):
        moved = working("AE", overrides=[{"action": "move", "date": "2026-12-03", "movedTo": "2026-12-07"}])
        answer = moved.is_working_day(D("2026-12-03"))
        self.assertTrue(answer.value)
        self.assertEqual(self.ids(answer), {("national_day", 2026)})

    def test_answer_is_not_a_plain_value(self):
        answer = working("AE").is_working_day(D("2025-10-15"))
        with self.assertRaises(TypeError):
            bool(answer)
        with self.assertRaises(TypeError):
            if answer:
                pass
        with self.assertRaises(TypeError):
            answer == True  # noqa: E712
        with self.assertRaises(TypeError):
            working("AE").next_working_day(D("2025-10-16")) == D("2025-10-17")


class StaleOverride(unittest.TestCase):
    """Review L3: a stale company override on a day the step does not need must not refuse it."""

    def test_only_a_needed_day_refuses(self):
        ae = working("AE", overrides=[{"action": "remove", "date": "2026-12-15"}])  # Tue 12-15 is no holiday
        self.assertEqual(ae.next_working_day(D("2026-12-07")).value, D("2026-12-08"))
        self.assertEqual(ae.previous_working_day(D("2026-12-20")).value, D("2026-12-18"))
        self.assertEqual(ae.add_working_days(D("2026-12-07"), 5).value, D("2026-12-14"))
        for fn, args in ((ae.next_working_day, (D("2026-12-14"),)), (ae.add_working_days, (D("2026-12-07"), 6)),
                         (ae.previous_working_day, (D("2026-12-16"),)), (ae.is_working_day, (D("2026-12-15"),))):
            with self.assertRaises(CalendarSettingsError) as ctx:
                fn(*args)
            self.assertEqual(ctx.exception.code, "holiday_override_target_missing")


if __name__ == "__main__":
    unittest.main()
