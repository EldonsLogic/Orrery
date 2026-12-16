"""Tests for holiday calendars in three layers (CMP-024). Expected computed dates come from the pinned Umm al-Qura
tables; every announced date here is synthetic test data, not a real announcement."""

from __future__ import annotations

import copy
import dataclasses
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest

from components.compliance.company_calendar import (
    Announcement,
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


SYNTHETIC_URL = "https://example.test/announcement"  # synthetic source: no announced date in this file is real
CORRECTION_URL = "https://example.test/correction"
LONG_URL = "https://example.test/" + "a" * (2048 - len("https://example.test/"))  # the longest accepted


def entry(**kw) -> dict:
    """A synthetic `announcedDates` entry: Saudi Eid al-Fitr 1448 (computed 2027-03-09 to 12) one day later.
    `accessed` defaults to `announcedOn`, so a fixture breaks only the rule it is about."""
    e = {"holidayId": "eid_al_fitr", "occurrenceYear": 1448, "dates": span("2027-03-10", 4),
         "announcedOn": "2027-03-08", "sourceUrl": SYNTHETIC_URL, **kw}
    return {"accessed": e["announcedOn"], **e}


def patch_release(root: Path, country: str, announced: list, overridable: tuple = ()) -> None:
    """A synthetic 0.1.1 patch release of the country's 0.1.0 pack under `root` (a temporary folder, never packs/)."""
    dst = root / country.lower() / "0.1.1"
    shutil.copytree(PACKS_DIR / country.lower() / "0.1.0", dst)
    for f in dst.glob("*.json"):  # pack.json, manifest.json and evidence.json each carry the version
        data = json.loads(f.read_text(encoding="utf-8"))
        data["version"] = "0.1.1"
        if f.name == "pack.json":
            data["localeDefaults"]["holidays"]["announcedDates"] = announced
            data["overridesPolicy"]["overridablePaths"] += list(overridable)
        f.write_text(json.dumps(data), encoding="utf-8")


class TestComputedLayer(unittest.TestCase):
    CASES = [  # (country, holiday, range start, range end, expected days)
        # SA Eid al-Fitr: 4 days from the day after 29 Ramadan (Article 24). 1447 Ramadan has 30 days, 1448 has 29.
        ("SA", "eid_al_fitr", "2026-03-01", "2026-03-31", span("2026-03-19", 4)),  # 30 Ramadan to 3 Shawwal 1447
        ("SA", "eid_al_fitr", "2027-03-01", "2027-03-31", span("2027-03-09", 4)),  # 1 to 4 Shawwal 1448
        ("SA", "eid_al_adha", "2026-05-01", "2026-05-31", span("2026-05-26", 4)),  # 9 to 12 Dhu al-Hijjah 1447
        ("SA", "national_day", "2026-01-01", "2026-12-31", ["2026-09-23"]),
        ("SA", "founding_day", "2021-01-01", "2022-12-31", ["2022-02-22"]),  # from 2022 only
        ("AE", "eid_al_fitr", "2026-03-01", "2026-03-31", span("2026-03-19", 4)),  # 1447 Ramadan has day 30
        ("AE", "eid_al_fitr", "2019-05-01", "2019-06-30", span("2019-06-04", 3)),  # 1440 Ramadan has 29 days
        ("AE", "national_day", "2026-01-01", "2026-12-31", ["2026-12-02", "2026-12-03"]),
        ("EG", "coptic_christmas", "2026-01-01", "2026-12-31", ["2026-01-07"]),
        ("EG", "eid_al_fitr", "2026-03-01", "2026-03-31", span("2026-03-20", 3)),
        ("QA", "eid_al_adha", "2026-05-01", "2026-05-31", span("2026-05-27", 3)),  # 10 Dhu al-Hijjah 1447
        ("QA", "national_day", "2026-01-01", "2026-12-31", ["2026-12-18"]),
        ("SA", "eid_al_fitr", "2000-01-01", "2000-12-31", span("2000-01-07", 4) + span("2000-12-26", 4)),  # 1420, 1421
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
        for country in ("EG", "QA"):
            self.assertTrue(all(h.source == "UNVERIFIED" and h.accessed is None
                                for h in calendar(country).holidays_between(D("2026-01-01"), D("2026-12-31"))))
        sa = calendar("SA").holidays_between(D("2026-01-01"), D("2026-12-31"))
        for h in sa:
            with self.subTest(holiday=h.holiday_id):
                if h.holiday_id in {"eid_al_fitr", "eid_al_adha"}:  # Article 24; the other two stay UNVERIFIED
                    self.assertEqual((h.source.startswith("https://www.hrsd.gov.sa/"), h.accessed), (True, "2026-12-10"))
                else:
                    self.assertEqual((h.source, h.accessed), ("UNVERIFIED", None))
        ae = calendar("AE").holidays_between(D("2026-01-01"), D("2026-12-31"))
        self.assertTrue(all(h.source.startswith("https://u.ae/") and h.accessed == "2026-12-10" for h in ae))

    def test_source_not_stamped_before_it_applies(self) -> None:
        # The UAE page cites a 2024 resolution whose effective date was not read; the SA text is the 2020 edition.
        for country, start, end in (("AE", "2019-01-01", "2024-12-31"), ("SA", "2019-01-01", "2019-12-31")):
            with self.subTest(country=country):
                old = calendar(country).holidays_between(D(start), D(end))
                self.assertTrue(old and all((h.source, h.accessed) == ("UNVERIFIED", None) for h in old))

    def test_sa_eid_al_fitr_follows_29_ramadan(self) -> None:
        # Every year 1440 to 1460 AH: four days from the day after 29 Ramadan, in 29-day and 30-day Ramadan years.
        from hijridate import Hijri
        cal, lengths = calendar("SA"), set()
        for year in range(1440, 1461):
            lengths.add(Hijri(year, 9, 1).month_length())
            first = mod._to_date(Hijri(year, 9, 29).to_gregorian()) + timedelta(days=1)
            with self.subTest(hijri_year=year):
                result = cal.holidays_between(first - timedelta(days=3), first + timedelta(days=6))
                self.assertEqual(days(result, "eid_al_fitr"), span(first.isoformat(), 4))
        self.assertEqual(lengths, {29, 30})

    def test_coinciding_holidays_both_returned(self) -> None:
        result = calendar("EG").holidays_between(D("2014-10-06"), D("2014-10-06"))
        self.assertEqual(sorted(h.holiday_id for h in result), ["armed_forces_day", "eid_al_adha"])

    def test_rule_tables(self) -> None:
        for (cal_id, _), rules in mod._RULES.items():
            ids = [r.holiday_id for r in rules]
            self.assertEqual(len(ids), len(set(ids)), cal_id)  # a duplicate id would silently drop a rule
            for r in rules:
                with self.subTest(calendar=cal_id, holiday=r.holiday_id):
                    self.assertIn(r.calendar, {"hijri", "gregorian"})
                    self.assertNotEqual(r.end is None, r.length is None)  # exactly one of end and length
                    if r.end is not None:
                        self.assertLessEqual(r.start, r.end)  # within one year, so no occurrence crosses a year end
                        if r.calendar == "hijri":
                            self.assertLessEqual(r.end[1], 29)  # every Hijri month has the end day
                    else:  # only the SA Eid al-Fitr: 30 Ramadan or 1 Shawwal plus 3 days stays inside Shawwal
                        self.assertEqual((r.calendar, r.start[0]), ("hijri", 9))
                        self.assertTrue(1 <= r.length <= 4)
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
    def ov(self, action, day: str, **kw) -> dict:
        return {"action": action, "date": day, "reason": "board decision", **kw}

    def test_add_remove_move(self) -> None:
        cal = calendar("SA", [self.ov("add", "2026-12-31", labels={"ar": "Year end ar", "en": "Year end"}),
                              self.ov("remove", "2026-02-22"),
                              self.ov("move", "2026-09-23", movedTo="2026-09-24")])
        result = cal.holidays_between(D("2026-01-01"), D("2026-12-31"))
        self.assertNotIn("2026-02-22", days(result))
        moved = [h for h in result if h.holiday_id == "national_day"]
        self.assertEqual([(h.day, h.layer, h.moved_from, h.source) for h in moved],
                         [(D("2026-09-24"), "override", D("2026-09-23"), "company")])
        added = [h for h in result if h.holiday_id == "company_day"]
        self.assertEqual([(h.day, h.labels, h.reason) for h in added],
                         [(D("2026-12-31"), (("ar", "Year end ar"), ("en", "Year end")), "board decision")])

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
        bad = [self.ov("remove", "2026-02-22", reason=None), self.ov("remove", "2026-02-22", reason=5),
               self.ov("remove", "2026-02-22", reason=["x"]),
               self.ov("remove", "2026-02-22", reason="x" * 201), self.ov("remove", "20260222"),
               self.ov("move", "2026-02-22", movedTo="2026-02-22"), self.ov("remove", "2026-02-22", labels={"en": "x"}),
               self.ov("add", "2026-02-22", movedTo="2026-02-23", labels={"en": "x"}), self.ov("add", "2026-02-20"),
               self.ov("add", "2026-02-20", labels={}), self.ov("shift", "2026-02-22"), "remove",
               self.ov("remove", "2026-02-22", extra=1), self.ov(["remove"], "2026-02-22"),
               self.ov({"a": 1}, "2026-02-22"), self.ov("add", "2026-02-20", labels={"en": "x"}),
               self.ov("add", "2026-02-20", labels={"ar": "x", "en": "x" * 201})]
        for item in bad:
            with self.subTest(item=item):
                code(self, "invalid_holiday_override", calendar, "SA", [item])
        code(self, "invalid_holiday_override", calendar, "SA", {"not": "a list"})

    def test_reason_optional_recorded(self) -> None:
        # Partner decision: a missing, empty or blank reason loads and is recorded as NO_REASON.
        add_labels = {"labels": {"ar": "x", "en": "x"}}
        for missing in ({}, {"reason": ""}, {"reason": " "}):
            with self.subTest(reason=missing):
                ovs = [{"action": "add", "date": "2026-12-31", **add_labels, **missing},
                       {"action": "remove", "date": "2026-02-22", **missing},
                       {"action": "move", "date": "2026-09-23", "movedTo": "2026-09-24", **missing}]
                cal = calendar("SA", ovs)
                self.assertEqual([o.reason for o in cal.overrides], [mod.NO_REASON] * 3)
                result = cal.holidays_between(D("2026-01-01"), D("2026-12-31"))
                self.assertEqual([h.reason for h in result if h.layer == "override"], [mod.NO_REASON] * 2)
        cal = calendar("SA", [self.ov("remove", "2026-02-22", reason="x" * 200),
                              self.ov("move", "2026-09-23", movedTo="2026-09-24")])
        self.assertEqual([o.reason for o in cal.overrides], ["x" * 200, "board decision"])
        self.assertEqual(mod.NO_REASON, "no reason given")
        cal = resolve_holiday_calendar("QA", PACKS_DIR, {"holidays": {"overrides": [
            {"action": "remove", "date": "2026-12-18"}]}}, version="0.1.0", environment="test")
        self.assertEqual([o.reason for o in cal.overrides], [mod.NO_REASON])
        self.assertEqual(days(cal.holidays_between(D("2026-12-01"), D("2026-12-31"))), [])

    def test_conflicts_refused(self) -> None:
        r = (D("2026-01-01"), D("2026-12-31"))
        code(self, "holiday_override_conflict", calendar, "SA",
             [self.ov("remove", "2026-02-22"), self.ov("move", "2026-09-23", movedTo="2026-02-22")])
        code(self, "holiday_override_conflict", calendar("SA", [self.ov("move", "2026-09-23", movedTo="2026-02-22")])
             .holidays_between, *r)  # onto an existing holiday
        code(self, "holiday_override_conflict", calendar("SA", [self.ov("add", "2026-09-23",
                                                                         labels={"ar": "x", "en": "x"})])
             .holidays_between, *r)
        code(self, "holiday_override_target_missing", calendar("SA", [self.ov("remove", "2026-09-24")])
             .holidays_between, *r)
        for item in (self.ov("remove", "2014-10-06"), self.ov("move", "2014-10-06", movedTo="2014-10-20")):
            with self.subTest(item=item):  # Armed Forces Day and Eid al-Adha share 2014-10-06
                code(self, "ambiguous_holiday_override", calendar("EG", [item]).holidays_between,
                     D("2014-10-01"), D("2014-10-31"))


class TestAnnouncedLayer(unittest.TestCase):
    MARCH = (D("2027-03-01"), D("2027-03-31"))

    def layers(self, cal, start=None, end=None) -> list[tuple[str, str, str]]:
        return [(h.day.isoformat(), h.holiday_id, h.layer)
                for h in cal.holidays_between(start or self.MARCH[0], end or self.MARCH[1])]

    def test_pack_patch_release_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            patch_release(Path(tmp), "SA", [entry()])
            cal = resolve_holiday_calendar("SA", Path(tmp), version="0.1.1", environment="test")
        self.assertEqual((cal.pack_version, cal.announcements), ("0.1.1", (Announcement(
            "eid_al_fitr", 1448, tuple(D(d) for d in span("2027-03-10", 4)), D("2027-03-08"), SYNTHETIC_URL,
            D("2027-03-08")),)))
        result = cal.holidays_between(*self.MARCH)
        self.assertEqual(days(result), span("2027-03-10", 4))
        self.assertTrue(all((h.layer, h.source, h.accessed) == ("announced", SYNTHETIC_URL, "2027-03-08")
                            for h in result))
        self.assertEqual(days(calendar("SA").holidays_between(*self.MARCH)), span("2027-03-09", 4))  # 0.1.0 as was
        self.assertTrue(all(h.layer == "computed" for h in cal.holidays_between(D("2026-03-01"), D("2026-03-31"))))

    def test_forward_only(self) -> None:
        # Announced on 2027-03-10, mid-span: the computed 2027-03-09 had passed and 03-10 is the announcement day
        # itself (partner decision 5 A), so both stay; the announced 03-11 to 13 follow, five days in total.
        cal = calendar("SA", announced=[entry(dates=span("2027-03-11", 3), announcedOn="2027-03-10")])
        self.assertEqual(self.layers(cal), [(d, "eid_al_fitr", "computed") for d in span("2027-03-09", 2)]
                         + [(d, "eid_al_fitr", "announced") for d in span("2027-03-11", 3)])
        self.assertTrue(cal.holidays_between(*self.MARCH)[0].source.startswith("https://www.hrsd.gov.sa/"))
        code(self, "invalid_announcement", calendar, "SA", announced=[entry(announcedOn="2027-03-11")])

    def test_announcement_day_itself_never_changes(self) -> None:
        # Partner decision 5 A: an entry may not list its own announcedOn day (a date has no time of day, so that
        # day may already be worked); a same-day extra holiday is a company `add`. The next day is accepted.
        code(self, "invalid_announcement", calendar, "SA", announced=[entry(announcedOn="2027-03-10")])
        code(self, "invalid_announcement", calendar, "SA",  # announced on a computed Eid day: still refused
             announced=[entry(dates=span("2027-03-09", 4), announcedOn="2027-03-09")])
        good = calendar("SA", announced=[entry(announcedOn="2027-03-09")])
        self.assertEqual(self.layers(good), [("2027-03-09", "eid_al_fitr", "computed")]
                         + [(d, "eid_al_fitr", "announced") for d in span("2027-03-10", 4)])
        code(self, "invalid_announcement", dataclasses.replace, good.announcements[0], announced_on=D("2027-03-10"),
             accessed=D("2027-03-10"))
        # An announcement made on a computed holiday day that lists only later days keeps that day as a holiday.
        cut = calendar("SA", announced=[entry(dates=["2027-03-10"], announcedOn="2027-03-09")])
        self.assertEqual(self.layers(cut), [("2027-03-09", "eid_al_fitr", "computed"),
                                            ("2027-03-10", "eid_al_fitr", "announced")])
        # Announced on 03-08 that Eid starts that same day: the pack lists only the later days and the company adds
        # 03-08 itself.
        code(self, "invalid_announcement", calendar, "SA", announced=[entry(dates=span("2027-03-08", 4))])
        add = {"action": "add", "date": "2027-03-08", "labels": {"ar": "x", "en": "x"}, "reason": "same-day news"}
        self.assertEqual(self.layers(calendar("SA", [add], [entry(dates=span("2027-03-09", 3))])),
                         [("2027-03-08", "company_day", "override")]
                         + [(d, "eid_al_fitr", "announced") for d in span("2027-03-09", 3)])

    def test_entry_size_limit(self) -> None:
        # Partner decision 6 A, our typo guard (not law): at most 14 listed days, and at most 2 unlisted days
        # between two consecutive listed days. Checked on construction too.
        ok = calendar("SA", announced=[entry(dates=span("2027-03-10", 14))])  # 14 days: the most accepted
        self.assertEqual(days(ok.holidays_between(*self.MARCH)), span("2027-03-10", 14))
        code(self, "implausible_announcement", calendar, "SA", announced=[entry(dates=span("2027-03-10", 15))])
        every_other = [(D("2027-03-10") + timedelta(days=2 * i)).isoformat() for i in range(14)]  # 14 days in 27
        self.assertEqual(days(calendar("SA", announced=[entry(dates=every_other)]).holidays_between(
            D("2027-03-01"), D("2027-04-30"))), every_other)
        code(self, "implausible_announcement", calendar, "SA", announced=[entry(dates=every_other + ["2027-04-07"])])
        thu_sun = calendar("SA", announced=[entry(dates=["2027-03-11", "2027-03-14"])])  # Fri and Sat unlisted: 2
        self.assertEqual(days(thu_sun.holidays_between(*self.MARCH)), ["2027-03-11", "2027-03-14"])
        for bad in (["2027-03-10", "2027-03-14"], ["2027-03-10", "2027-03-11", "2027-03-15"]):  # 3 unlisted days
            with self.subTest(bad=bad):
                code(self, "implausible_announcement", calendar, "SA", announced=[entry(dates=bad)])
        good = ok.announcements[0]
        for kw in ({"dates": tuple(D(d) for d in span("2027-03-10", 15))},
                   {"dates": (D("2027-03-10"), D("2027-03-14"))}):
            with self.subTest(kw=kw):
                code(self, "implausible_announcement", dataclasses.replace, good, **kw)

    def test_correction_never_changes_an_earlier_day(self) -> None:
        # Review M1: patch 0.1.1 ships A (announced 03-08: 03-10 to 13), patch 0.1.2 adds B (announced 03-11: 03-12 to
        # 14). Each entry replaces only days after its own announcement (5 A), so 2027-03-09 stays a working day.
        a, b = entry(), entry(dates=span("2027-03-12", 3), announcedOn="2027-03-11", sourceUrl=CORRECTION_URL)
        both, only_a = calendar("SA", announced=[a, b]), calendar("SA", announced=[a])
        self.assertEqual([(h.day.isoformat(), h.layer, h.source, h.accessed)
                          for h in both.holidays_between(*self.MARCH)],
                         [(d, "announced", SYNTHETIC_URL, "2027-03-08") for d in span("2027-03-10", 2)]
                         + [(d, "announced", CORRECTION_URL, "2027-03-11") for d in span("2027-03-12", 3)])
        before_b = (self.MARCH[0], D("2027-03-11"))  # up to and including B's own announcement day
        self.assertEqual(both.holidays_between(*before_b), only_a.holidays_between(*before_b))
        self.assertEqual(calendar("SA", announced=[b, a]), both)  # pack list order does not matter
        swapped = dataclasses.replace(both, announcements=both.announcements[::-1])  # nor the stored order
        self.assertEqual(swapped.holidays_between(*self.MARCH), both.holidays_between(*self.MARCH))
        c = entry(dates=["2027-03-13"], announcedOn="2027-03-11", sourceUrl=CORRECTION_URL)  # Eid ends a day sooner
        self.assertEqual(days(calendar("SA", announced=[a, c]).holidays_between(*self.MARCH)),
                         ["2027-03-10", "2027-03-11", "2027-03-13"])  # 03-11 kept from A; 03-12 dropped
        code(self, "conflicting_announcement", calendar, "SA",
             announced=[a, entry(sourceUrl=CORRECTION_URL)])  # same occurrence, same day: no order says which wins

    def test_announcement_checked_on_construction(self) -> None:
        # Review L4: in-process code that builds or replaces an entry meets the same date checks as pack data.
        good = calendar("SA", announced=[entry()]).announcements[0]
        for kw in ({"dates": (D("2027-03-01"),), "announced_on": D("2027-03-20"), "accessed": D("2027-03-20")},
                   {"dates": ()}, {"dates": [D("2027-03-10")]}, {"dates": (D("2027-03-11"), D("2027-03-10"))},
                   {"dates": (D("2027-03-10"), D("2027-03-10"))}, {"accessed": D("2027-03-07")}):
            with self.subTest(kw=kw):
                code(self, "invalid_announcement", dataclasses.replace, good, **kw)

    def test_announced_day_in_the_previous_hijri_year(self) -> None:
        # 1 Muharram 1449 announced a day before the tables: a one-day query in Hijri 1448 still finds it.
        rule = next(r for r in mod._RULES[("ae.holidays", "0.1.0")] if r.holiday_id == "islamic_new_year")
        day = mod._occurrence(rule, 1449)[0] - timedelta(days=1)
        cal = calendar("AE", announced=[entry(holidayId="islamic_new_year", occurrenceYear=1449,
                                              dates=[day.isoformat()],
                                              announcedOn=(day - timedelta(days=1)).isoformat())])
        self.assertEqual(self.layers(cal, day, day), [(day.isoformat(), "islamic_new_year", "announced")])

    def test_wrong_occurrence_refused(self) -> None:
        for bad in (entry(occurrenceYear=1447),  # 2027 dates filed under 1447
                    entry(holidayId="national_day", occurrenceYear=2026, dates=["2027-09-23"],
                          announcedOn="2026-09-01"),  # lands on the 2027 occurrence
                    entry(holidayId="founding_day", occurrenceYear=2021, dates=["2021-02-22"],
                          announcedOn="2021-02-01"),  # the rule starts in 2022
                    entry(holidayId="national_day", occurrenceYear=2027, dates=["2028-03-24"],
                          announcedOn="2028-03-01"),  # exactly as near 2028 (183 days each way): a tie is refused
                    entry(holidayId="national_day", occurrenceYear=2027, dates=["2027-03-01"],
                          announcedOn="2027-02-28"),  # nearer the 2026 occurrence
                    entry(holidayId="founding_day", occurrenceYear=2022, dates=["1950-02-22"],
                          announcedOn="1950-01-01"),  # nearer 2021, a year before the rule starts
                    # Every day is checked, within the size limit: 1447 ends 2026-03-22, 1448 runs 2027-03-09 to 12,
                    # 1449 starts 2028-02-26. First day 175 days after 1447, 177 before 1448: nearer 1447.
                    entry(dates=["2026-09-13", "2026-09-15"], announcedOn="2026-09-01"),
                    # Last day 176 days after 1448, 175 before 1449: nearer 1449 (the first day is nearer 1448).
                    entry(dates=["2027-09-03", "2027-09-04"], announcedOn="2027-08-01")):
            with self.subTest(bad=bad):
                code(self, "wrong_occurrence", calendar, "SA", announced=[bad])
        near = entry(holidayId="national_day", occurrenceYear=2027, dates=["2028-03-23"],
                     announcedOn="2028-03-01")  # 182 days after 2027, 184 before 2028
        self.assertEqual(self.layers(calendar("SA", announced=[near]), D("2028-03-23"), D("2028-03-23")),
                         [("2028-03-23", "national_day", "announced")])
        rule = next(r for r in mod._RULES[("sa.holidays", "0.1.0")] if r.holiday_id == "eid_al_adha")
        last = [d + timedelta(days=1) for d in mod._occurrence(rule, 1500)]  # 1501 is off the tables: no neighbour
        cal = calendar("SA", announced=[entry(holidayId="eid_al_adha", occurrenceYear=1500,
                                              dates=[d.isoformat() for d in last],
                                              announcedOn=(last[0] - timedelta(days=1)).isoformat())])
        self.assertEqual(days(cal.holidays_between(last[0], last[-1]), "eid_al_adha"), [d.isoformat() for d in last])
        code(self, "calendar_range", calendar, "SA", announced=[entry(occurrenceYear=1501)])
        code(self, "calendar_range", calendar, "SA", announced=[entry(holidayId="national_day", occurrenceYear=10**20)])
        for year, day in ((1900, "1900-09-23"), (3000, "3000-09-23")):  # review L2: days no query can serve
            code(self, "calendar_range", calendar, "SA", announced=[entry(
                holidayId="national_day", occurrenceYear=year, dates=[day], announcedOn=day[:-2] + "22")])
        code(self, "calendar_range", calendar, "SA", announced=[entry(  # 400 days before Eid al-Fitr 1365
            occurrenceYear=1365, dates=["1945-07-23"], announcedOn="1945-07-01")])

    def test_malformed_refused(self) -> None:
        missing = entry()
        del missing["accessed"]
        for bad in (entry(publisher="pack-owner"), missing, "eid_al_fitr", entry(holidayId=5),
                    entry(occurrenceYear=True), entry(occurrenceYear="1448"), entry(dates=[]),
                    entry(dates="2027-03-10"), entry(dates=["20270310"]), entry(dates=["2027-03-10", "2027-03-10"]),
                    entry(sourceUrl="http://example.test/a"), entry(sourceUrl="https://"),
                    entry(sourceUrl="UNVERIFIED"), entry(sourceUrl=5), entry(announcedOn="2027-3-8"),
                    entry(accessed=None), entry(accessed="2027-03-07"),  # read before it was announced
                    [entry()], entry(dates=[{"d": "2027-03-10"}]), entry(holidayId={"id": "eid_al_fitr"}),
                    *(entry(sourceUrl=u) for u in ("https://?", "https://@", "https://example.test/\x00",
                                                   "https://example.test/\u202e", "https://user:pw@example.test/",
                                                   "https://user@example.test/", "https://example.test:http/",
                                                   LONG_URL + "a",  # fix round 2 (L5): labels and port range
                                                   "https://.", "https://-", "https://a..b/x", "https://.a.com/x",
                                                   "https://a.com./x", "https://a.com:99999/x", "https://a.com:0/x",
                                                   "https://a.com:65536/x", "https://a.com:00000/x"))):
            with self.subTest(bad=bad):
                code(self, "invalid_announcement", calendar, "SA", announced=[bad])
        code(self, "invalid_announcement", calendar, "SA", announced={"not": "a list"})
        for url in ("https://example.test:8443/a/b?c=d#e", LONG_URL,  # port, query, fragment; 2,048 characters
                    "https://a.com:65535/x", "https://a.com:1/x", "https://x-1.a.com", mod._UAE, mod._SA):
            self.assertEqual(calendar("SA", announced=[entry(sourceUrl=url)]).announcements[0].source_url, url)
        code(self, "unknown_holiday", calendar, "EG", announced=[entry(holidayId="sham_el_nessim")])
        code(self, "conflicting_announcement", calendar, "SA", announced=[entry(), entry(dates=["2027-03-10"])])
        self.assertEqual({h.layer for h in calendar("SA", announced=[]).holidays_between(*self.MARCH)}, {"computed"})

    def test_precedence_override_announced_computed(self) -> None:
        ov = {"action": "move", "date": "2027-03-11", "movedTo": "2027-03-20", "reason": "board decision"}
        self.assertEqual(self.layers(calendar("SA", [ov], [entry()])),
                         [("2027-03-10", "eid_al_fitr", "announced"), ("2027-03-12", "eid_al_fitr", "announced"),
                          ("2027-03-13", "eid_al_fitr", "announced"), ("2027-03-20", "eid_al_fitr", "override")])
        stale = {"action": "remove", "date": "2027-03-09"}  # the computed day the announcement replaced
        code(self, "holiday_override_target_missing", calendar("SA", [stale], [entry()]).holidays_between,
             *self.MARCH)
        # A company day added just after the computed Eid: fine until a patch release announces Eid onto it, then
        # every query touching that day refuses until an admin fixes the override (disclosed in the spec).
        extra = {"action": "add", "date": "2027-03-13", "labels": {"ar": "x", "en": "x"}}
        self.assertEqual(days(calendar("SA", [extra]).holidays_between(*self.MARCH))[-1], "2027-03-13")
        code(self, "holiday_override_conflict", calendar("SA", [extra], [entry()]).holidays_between, *self.MARCH)
        # Review L7: a move onto a day an announcement now covers refuses even a query for the day moved from.
        onto = {"action": "move", "date": "2027-03-09", "movedTo": "2027-03-13"}
        self.assertEqual(calendar("SA", [onto]).holidays_between(D("2027-03-09"), D("2027-03-09")), ())
        code(self, "holiday_override_conflict", calendar("SA", [onto], [entry(announcedOn="2027-03-09")])
             .holidays_between, D("2027-03-09"), D("2027-03-09"))

    def test_company_cannot_set_announced_dates(self) -> None:
        with self.assertRaises(OverrideRejectedError):  # not in any shipped pack's overridablePaths
            resolve_holiday_calendar("SA", PACKS_DIR, {"holidays": {"announcedDates": [entry()]}}, version="0.1.0",
                                     environment="test")
        with tempfile.TemporaryDirectory() as tmp:  # a pack that wrongly allows it: the framework accepts, we refuse
            patch_release(Path(tmp), "SA", [entry()], overridable=("holidays.announcedDates",))
            for company in ([], [entry(dates=["2027-03-11"])]):  # erasing the pack's dates or adding one
                with self.subTest(company=company):
                    code(self, "untrusted_publisher", resolve_holiday_calendar, "SA", Path(tmp),
                         {"holidays": {"announcedDates": company}}, version="0.1.1", environment="test")
        p = pack("SA")  # the parent path is unreachable through today's framework, so probe the resolved dict
        for path in ("holidays", "holidays.announcedDates", "holidays.announcedDates.0.dates"):
            with self.subTest(path=path):
                code(self, "untrusted_publisher", holiday_calendar_from_pack, {**p, "appliedOverrides": [path]})
        holiday_calendar_from_pack({**p, "appliedOverrides": ["holidays.overrides", "holidays.announcedDatesX"]})
        with self.assertRaises(TypeError):  # no caller-supplied announcements
            calendar("SA").holidays_between(*self.MARCH, announcements=[])  # type: ignore[call-arg]


class TestRefusals(unittest.TestCase):
    def test_unknown_country_and_calendar(self) -> None:
        with self.assertRaises(UnknownCountryError):
            resolve_holiday_calendar("ZZ", PACKS_DIR, version="0.1.0", environment="test")
        p = copy.deepcopy(pack("SA"))
        p["locale"]["holidays"]["calendarRef"] = {"id": "sa.holidays", "version": "9.9.9"}
        code(self, "unknown_holiday_calendar", holiday_calendar_from_pack, p)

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
