"""Tests for holiday calendars, computed layer and company overrides (CMP-024 slice 1). Expected dates come from the
pinned Umm al-Qura tables."""

from __future__ import annotations

import copy
import dataclasses
from datetime import date, datetime, timedelta
from pathlib import Path
import re
import unittest

from components.compliance.company_calendar import (
    CalendarSettingsError,
    holiday_calendar_from_pack,
    resolve_holiday_calendar,
)
from components.compliance.company_calendar import holidays as mod
from components.compliance.country_pack import OverrideRejectedError, UnknownCountryError, resolve_country_pack

PACKS_DIR = Path(__file__).resolve().parents[2] / "country_pack" / "packs"
D = date.fromisoformat


def pack(country: str) -> dict:
    return resolve_country_pack(country, PACKS_DIR, None, version="0.1.0", environment="test")


def calendar(country: str, overrides=None, announced=None):
    p = copy.deepcopy(pack(country))
    if overrides is not None:
        p["locale"]["holidays"]["overrides"] = overrides
    if announced is not None:
        p["locale"]["holidays"]["announcedDates"] = announced
    return holiday_calendar_from_pack(p)


def days(holidays, holiday_id=None):
    return [h.day.isoformat() for h in holidays if holiday_id in (None, h.holiday_id)]


def span(first: str, n: int) -> list[str]:
    return [(D(first) + timedelta(days=i)).isoformat() for i in range(n)]


def code(test: unittest.TestCase, expected: str, fn, *args, **kw) -> None:
    with test.assertRaises(CalendarSettingsError) as ctx:
        fn(*args, **kw)
    test.assertEqual(ctx.exception.code, expected)


class TestComputedLayer(unittest.TestCase):
    CASES = [  # (country, holiday, range start, range end, expected days)
        ("SA", "eid_al_fitr", "2026-03-01", "2026-03-31", span("2026-03-20", 4)),  # 1 Shawwal 1447
        ("SA", "national_day", "2026-01-01", "2026-12-31", ["2026-09-23"]),
        ("SA", "founding_day", "2021-01-01", "2022-12-31", ["2022-02-22"]),  # from 2022 only
        ("AE", "eid_al_fitr", "2026-03-01", "2026-03-31", span("2026-03-19", 4)),  # 1447 Ramadan has day 30
        ("AE", "eid_al_fitr", "2019-05-01", "2019-06-30", span("2019-06-04", 3)),  # 1440 Ramadan has 29 days
        ("AE", "national_day", "2026-01-01", "2026-12-31", ["2026-12-02", "2026-12-03"]),
        ("EG", "coptic_christmas", "2026-01-01", "2026-12-31", ["2026-01-07"]),
        ("EG", "eid_al_fitr", "2026-03-01", "2026-03-31", span("2026-03-20", 3)),
        ("QA", "eid_al_adha", "2026-05-01", "2026-05-31", span("2026-05-27", 3)),  # 10 Dhu al-Hijjah 1447
        ("QA", "national_day", "2026-01-01", "2026-12-31", ["2026-12-18"]),
        ("SA", "eid_al_fitr", "2000-01-01", "2000-12-31", span("2000-01-08", 4) + span("2000-12-27", 4)),  # 1420, 1421
        ("SA", "eid_al_fitr", "2026-03-22", "2026-03-22", ["2026-03-22"]),  # range starts mid-Eid
        ("AE", "islamic_new_year", "2026-06-10", "2026-06-20", ["2026-06-16"]),  # range crosses 1 Muharram 1448
    ]

    def test_cases(self) -> None:
        for country, hid, start, end, expected in self.CASES:
            with self.subTest(country=country, holiday=hid, start=start):
                result = calendar(country).holidays_between(D(start), D(end))
                self.assertEqual(days(result, hid), expected)
                self.assertTrue(all(h.layer == "computed" for h in result))

    def test_sources(self) -> None:
        for country in ("SA", "EG", "QA"):
            self.assertTrue(all(h.source == "UNVERIFIED" and h.accessed is None
                                for h in calendar(country).holidays_between(D("2026-01-01"), D("2026-12-31"))))
        ae = calendar("AE").holidays_between(D("2026-01-01"), D("2026-12-31"))
        self.assertTrue(all(h.source.startswith("https://u.ae/") and h.accessed == "2026-12-10" for h in ae))

    def test_coinciding_holidays_both_returned(self) -> None:
        result = calendar("EG").holidays_between(D("2014-10-06"), D("2014-10-06"))
        self.assertEqual(sorted(h.holiday_id for h in result), ["armed_forces_day", "eid_al_adha"])

    def test_rule_tables(self) -> None:
        for (cal_id, _), rules in mod._RULES.items():
            for r in rules:
                with self.subTest(calendar=cal_id, holiday=r.holiday_id):
                    self.assertIn(r.calendar, {"hijri", "gregorian"})
                    self.assertLessEqual(r.start, r.end)  # within one year, so no occurrence crosses a year end
                    if r.calendar == "hijri":
                        self.assertLessEqual(r.end[1], 29)  # every Hijri month has the end day
                    if r.source != "UNVERIFIED":
                        self.assertTrue(r.source.startswith("https://"))
                        self.assertRegex(r.accessed or "", r"^\d{4}-\d{2}-\d{2}$")
        for country in ("SA", "AE", "EG", "QA"):
            self.assertEqual(calendar(country).calendar_id, f"{country.lower()}.holidays")

    def test_deterministic_and_frozen(self) -> None:
        cal = calendar("SA")
        a, b = cal.holidays_between(D("2026-01-01"), D("2026-12-31")), cal.holidays_between(D("2026-01-01"), D("2026-12-31"))
        self.assertEqual(a, b)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            a[0].day = D("2026-01-01")  # type: ignore[misc]


class TestCompanyOverrides(unittest.TestCase):
    def ov(self, action: str, day: str, **kw) -> dict:
        return {"action": action, "date": day, "reason": "board decision", **kw}

    def test_add_remove_move(self) -> None:
        cal = calendar("SA", [self.ov("add", "2026-12-31", labels={"en": "Year end"}),
                              self.ov("remove", "2026-02-22"),
                              self.ov("move", "2026-09-23", movedTo="2026-09-24")])
        result = cal.holidays_between(D("2026-01-01"), D("2026-12-31"))
        self.assertNotIn("2026-02-22", days(result))
        moved = [h for h in result if h.holiday_id == "national_day"]
        self.assertEqual([(h.day, h.layer, h.moved_from, h.source) for h in moved],
                         [(D("2026-09-24"), "override", D("2026-09-23"), "company")])
        added = [h for h in result if h.holiday_id == "company_day"]
        self.assertEqual([(h.day, h.labels, h.reason) for h in added],
                         [(D("2026-12-31"), (("en", "Year end"),), "board decision")])

    def test_move_across_range_edge(self) -> None:
        cal = calendar("SA", [self.ov("move", "2026-09-23", movedTo="2026-10-01")])
        self.assertEqual(days(cal.holidays_between(D("2026-09-01"), D("2026-09-30")), "national_day"), [])
        self.assertEqual(days(cal.holidays_between(D("2026-10-01"), D("2026-10-31")), "national_day"), ["2026-10-01"])

    def test_order_independent(self) -> None:
        ovs = [self.ov("remove", "2026-02-22"), self.ov("move", "2026-09-23", movedTo="2026-09-24")]
        r = (D("2026-01-01"), D("2026-12-31"))
        self.assertEqual(calendar("SA", ovs).holidays_between(*r), calendar("SA", ovs[::-1]).holidays_between(*r))

    def test_end_to_end_through_framework(self) -> None:
        cal = resolve_holiday_calendar("QA", PACKS_DIR, {"holidays": {"overrides": [self.ov("remove", "2026-12-18")]}},
                                       version="0.1.0", environment="test")
        self.assertEqual(days(cal.holidays_between(D("2026-12-01"), D("2026-12-31"))), [])

    def test_malformed_refused(self) -> None:
        bad = [{"action": "remove", "date": "2026-02-22"}, self.ov("remove", "2026-02-22", reason=" "),
               self.ov("remove", "2026-02-22", reason="x" * 201), self.ov("remove", "20260222"),
               self.ov("move", "2026-02-22", movedTo="2026-02-22"), self.ov("remove", "2026-02-22", labels={"en": "x"}),
               self.ov("add", "2026-02-22", movedTo="2026-02-23", labels={"en": "x"}), self.ov("add", "2026-02-20"),
               self.ov("add", "2026-02-20", labels={}), self.ov("shift", "2026-02-22"), "remove",
               self.ov("remove", "2026-02-22", extra=1)]
        for item in bad:
            with self.subTest(item=item):
                code(self, "invalid_holiday_override", calendar, "SA", [item])
        code(self, "invalid_holiday_override", calendar, "SA", {"not": "a list"})

    def test_conflicts_refused(self) -> None:
        r = (D("2026-01-01"), D("2026-12-31"))
        code(self, "holiday_override_conflict", calendar, "SA",
             [self.ov("remove", "2026-02-22"), self.ov("move", "2026-09-23", movedTo="2026-02-22")])
        code(self, "holiday_override_conflict", calendar("SA", [self.ov("move", "2026-09-23", movedTo="2026-02-22")])
             .holidays_between, *r)  # onto an existing holiday
        code(self, "holiday_override_conflict", calendar("SA", [self.ov("add", "2026-09-23", labels={"en": "x"})])
             .holidays_between, *r)
        code(self, "holiday_override_target_missing", calendar("SA", [self.ov("remove", "2026-09-24")])
             .holidays_between, *r)
        for item in (self.ov("remove", "2014-10-06"), self.ov("move", "2014-10-06", movedTo="2014-10-20")):
            with self.subTest(item=item):  # Armed Forces Day and Eid al-Adha share 2014-10-06
                code(self, "ambiguous_holiday_override", calendar("EG", [item]).holidays_between,
                     D("2014-10-01"), D("2014-10-31"))


class TestRefusals(unittest.TestCase):
    def test_unknown_country_and_calendar(self) -> None:
        with self.assertRaises(UnknownCountryError):
            resolve_holiday_calendar("ZZ", PACKS_DIR, version="0.1.0", environment="test")
        p = copy.deepcopy(pack("SA"))
        p["locale"]["holidays"]["calendarRef"] = {"id": "sa.holidays", "version": "9.9.9"}
        code(self, "unknown_holiday_calendar", holiday_calendar_from_pack, p)

    def test_announced_dates_refused_until_publisher_decided(self) -> None:
        # Slice 1 has no announced layer: a pack carrying announced dates is refused, never silently ignored.
        raw = {"holidayId": "national_day", "occurrenceYear": 2027, "dates": ["2027-09-26"], "publisher": "x",
               "announcedOn": "2027-09-01", "sourceUrl": "https://example.test/b", "accessed": "2027-09-01"}
        code(self, "untrusted_publisher", calendar, "SA", announced=[raw])
        code(self, "invalid_announcement", calendar, "SA", announced={"not": "a list"})
        self.assertEqual(calendar("SA", announced=[]).holidays_between(D("2026-09-23"), D("2026-09-23"))[0].layer,
                         "computed")

    def test_company_cannot_publish_announcements(self) -> None:
        with self.assertRaises(OverrideRejectedError):
            resolve_holiday_calendar("SA", PACKS_DIR, {"holidays": {"announcedDates": []}}, version="0.1.0",
                                     environment="test")

    def test_hijri_range_and_inputs(self) -> None:
        cal = calendar("SA")
        lo, hi = mod._hijri_span()
        self.assertEqual((lo, hi), (D("1945-12-05"), D("2077-11-16")))  # 1 Muharram 1365 to the end of 1500 AH
        code(self, "calendar_range", cal.holidays_between, lo - timedelta(days=1), lo)
        code(self, "calendar_range", cal.holidays_between, hi, hi + timedelta(days=1))
        cal.holidays_between(lo, lo)  # the edges themselves are served
        cal.holidays_between(hi, hi)
        code(self, "invalid_date", cal.holidays_between, datetime(2026, 1, 1), D("2026-01-02"))
        code(self, "invalid_date", cal.holidays_between, "2026-01-01", D("2026-01-02"))
        code(self, "invalid_range", cal.holidays_between, D("2026-01-02"), D("2026-01-01"))

    def test_source_has_no_lunar_arithmetic(self) -> None:
        # Hijri dates come only from the pinned tables: no synodic month or lunar-year length in the code.
        source = Path(mod.__file__).read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"29\.53|\b35[45]\b|\b1[01]\s*/\s*30\b", source))


if __name__ == "__main__":
    unittest.main()
