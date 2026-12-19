"""Tests for company fiscal-year boundaries (CMP-025). Packs are read only through the public pack API.

Expected Hijri boundaries are the pinned `hijridate` table's own conversions; the table's accuracy against the
official Umm al-Qura calendar is UNVERIFIED (Q-145), so these pin behaviour, not the official calendar.
"""

from __future__ import annotations

import ast
import copy
from datetime import date, datetime, timedelta
from pathlib import Path
import unittest

from hijridate import Hijri

from components.compliance.company_calendar.fiscal_year import (
    HIJRI_START_MAX_DAY,
    MIN_HIJRI_YEAR,
    NOT_BUILT_SOURCES,
    SOURCE_COMPUTED,
    FiscalYear,
    FiscalYearSettings,
    fiscal_year_containing,
    fiscal_year_settings_from_pack,
    resolve_fiscal_year_settings,
)
from components.compliance.company_calendar.settings import CalendarSettingsError
from components.compliance.country_pack import (
    CountryPackError,
    OverrideRejectedError,
    PackNotFoundError,
    PackValidationError,
    resolve_country_pack,
)

PACKS_DIR = Path(__file__).resolve().parents[2] / "country_pack" / "packs"
MARKETS = ("SA", "AE", "EG", "QA")


def resolve(country: str, overrides=None, **kw) -> FiscalYearSettings:
    kw.setdefault("environment", "test")
    return resolve_fiscal_year_settings(country, PACKS_DIR, overrides, version="0.1.0", **kw)


def hijri_fy(month: int, day: int) -> dict:
    return {"fiscalYear": {"type": "hijri", "startMonth": month, "startDay": day}}


def g(year: int, month: int, day: int) -> date:
    """Gregorian date of a Hijri date, from the pinned table."""
    x = Hijri(year, month, day).to_gregorian()
    return date(x.year, x.month, x.day)


def literal_numbers(source: str) -> set:
    """Literal numbers in `source` (bool is not a number here)."""
    return {n.value for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool)}


class StrEq(str):
    """A str subclass; exact type checks must refuse it."""


def settings(**kw) -> FiscalYearSettings:
    base = dict(country_code="SA", pack_id="sa", pack_version="0.1.0", evidence_status="unverified",
                year_type="gregorian", start_month=1, start_day=1, start_explicit=False)
    base.update(kw)
    return FiscalYearSettings(**base)


class TestPackDefaults(unittest.TestCase):
    def test_every_market_default_is_the_calendar_year(self) -> None:
        for cc in MARKETS:
            with self.subTest(cc=cc):
                s = resolve(cc)
                self.assertEqual((s.country_code, s.year_type, s.start_month, s.start_day), (cc, "gregorian", 1, 1))
                self.assertFalse(s.start_explicit)
                self.assertEqual(s.evidence_status, "unverified")  # carried through, never hidden
                fy = fiscal_year_containing(s, date(2026, 6, 15))
                self.assertEqual((fy.start, fy.end, fy.start_year), (date(2026, 1, 1), date(2026, 12, 31), 2026))
                self.assertEqual(fy.source, SOURCE_COMPUTED)
                self.assertEqual(fy.evidence_status, "unverified")

    def test_settings_from_an_already_resolved_pack(self) -> None:
        pack = resolve_country_pack("SA", PACKS_DIR, hijri_fy(9, 1), version="0.1.0", environment="test")
        self.assertEqual(fiscal_year_settings_from_pack(pack, hijri_fy(9, 1)), resolve("SA", hijri_fy(9, 1)))

    def test_evidence_status_is_carried_from_the_pack(self) -> None:
        # Every shipped pack is unverified, so a synthetic status shows the value is read, not assumed.
        pack = copy.deepcopy(resolve_country_pack("SA", PACKS_DIR, None, version="0.1.0", environment="test"))
        pack["evidenceStatus"] = "secondary"
        s = fiscal_year_settings_from_pack(pack, None)
        self.assertEqual(s.evidence_status, "secondary")
        self.assertEqual(fiscal_year_containing(s, date(2026, 6, 15)).evidence_status, "secondary")

    def test_unbuilt_layers_are_listed(self) -> None:
        self.assertEqual(NOT_BUILT_SOURCES, ("company_override", "announced"))

    def test_results_are_immutable(self) -> None:
        fy = fiscal_year_containing(resolve("SA"), date(2026, 6, 15))
        self.assertIsInstance(fy, FiscalYear)
        with self.assertRaises(Exception):
            fy.start = date(2026, 2, 1)  # type: ignore[misc]


class TestGregorian(unittest.TestCase):
    def test_non_january_start_boundaries(self) -> None:
        for cc in MARKETS:
            s = resolve(cc, {"fiscalYear": {"startMonth": 7, "startDay": 1}})
            with self.subTest(cc=cc):
                self.assertTrue(s.start_explicit)
                for day in (date(2026, 7, 1), date(2026, 12, 31), date(2027, 6, 30)):
                    fy = fiscal_year_containing(s, day)
                    self.assertEqual((fy.start, fy.end, fy.start_year), (date(2026, 7, 1), date(2027, 6, 30), 2026))
                self.assertEqual(fiscal_year_containing(s, date(2026, 6, 30)).start, date(2025, 7, 1))
                self.assertEqual(fiscal_year_containing(s, date(2027, 7, 1)).start, date(2027, 7, 1))

    def test_first_and_last_day_of_a_calendar_year(self) -> None:
        s = resolve("AE")
        self.assertEqual(fiscal_year_containing(s, date(2026, 1, 1)).start_year, 2026)
        self.assertEqual(fiscal_year_containing(s, date(2025, 12, 31)).start_year, 2025)

    def test_leap_years_in_a_year_spanning_february(self) -> None:
        s = resolve("EG", {"fiscalYear": {"startMonth": 3, "startDay": 1}})
        self.assertEqual(fiscal_year_containing(s, date(2028, 2, 29)).end, date(2028, 2, 29))  # leap year
        self.assertEqual(fiscal_year_containing(s, date(2027, 2, 28)).end, date(2027, 2, 28))
        self.assertEqual(fiscal_year_containing(s, date(2028, 3, 1)).start, date(2028, 3, 1))

    def test_29_february_start_refused(self) -> None:
        with self.assertRaises(OverrideRejectedError) as ctx:
            resolve("QA", {"fiscalYear": {"startMonth": 2, "startDay": 29}})
        self.assertEqual(ctx.exception.code, "start_date_not_exist")

    def test_dates_that_never_exist_refused(self) -> None:
        for month, day in ((2, 30), (2, 31), (4, 31), (6, 31), (9, 31), (11, 31)):
            with self.subTest(month=month, day=day), self.assertRaises(OverrideRejectedError) as ctx:
                resolve("SA", {"fiscalYear": {"startMonth": month, "startDay": day}})
            self.assertEqual(ctx.exception.code, "start_date_not_exist")

    def test_last_day_of_a_month_start_that_always_exists(self) -> None:
        s = resolve("SA", {"fiscalYear": {"startMonth": 3, "startDay": 31}})
        fy = fiscal_year_containing(s, date(2026, 3, 31))
        self.assertEqual((fy.start, fy.end), (date(2026, 3, 31), date(2027, 3, 30)))

    def test_out_of_range_dates_fail_closed(self) -> None:
        s = resolve("SA", {"fiscalYear": {"startMonth": 7, "startDay": 1}})
        for day in (date.max, date.min):
            with self.subTest(day=day), self.assertRaises(CalendarSettingsError) as ctx:
                fiscal_year_containing(s, day)
            self.assertEqual(ctx.exception.code, "calendar_range")


class TestHijri(unittest.TestCase):
    def test_explicit_start_boundaries(self) -> None:
        s = resolve("SA", hijri_fy(9, 1))
        self.assertTrue(s.start_explicit)
        fy = fiscal_year_containing(s, date(2026, 12, 10))  # 1448-07-01 AH
        self.assertEqual((fy.year_type, fy.start_year), ("hijri", 1447))
        self.assertEqual((fy.start, fy.end), (g(1447, 9, 1), g(1448, 9, 1) - timedelta(days=1)))
        self.assertEqual((fy.start, fy.end), (date(2026, 2, 18), date(2027, 2, 7)))  # pinned table values
        self.assertEqual(fy.source, SOURCE_COMPUTED)

    def test_first_and_last_day(self) -> None:
        s = resolve("SA", hijri_fy(9, 1))
        first, last = g(1447, 9, 1), g(1448, 9, 1) - timedelta(days=1)
        self.assertEqual(fiscal_year_containing(s, first).start, first)
        self.assertEqual(fiscal_year_containing(s, last).end, last)
        self.assertEqual(fiscal_year_containing(s, first - timedelta(days=1)).start_year, 1446)
        self.assertEqual(fiscal_year_containing(s, last + timedelta(days=1)).start_year, 1448)

    def test_explicit_first_of_muharram_is_accepted(self) -> None:
        # The same value as the pack's, but set by the company: explicit.
        fy = fiscal_year_containing(resolve("SA", hijri_fy(1, 1)), date(2026, 12, 10))
        self.assertEqual((fy.start, fy.end, fy.start_year), (g(1448, 1, 1), g(1449, 1, 1) - timedelta(days=1), 1448))

    def test_hijri_year_is_shorter_than_a_gregorian_year(self) -> None:
        fy = fiscal_year_containing(resolve("SA", hijri_fy(1, 1)), date(2026, 12, 10))
        self.assertLess((fy.end - fy.start).days, (date(2027, 12, 10) - date(2026, 12, 10)).days)

    def test_day_30_start_refused_when_settings_are_built(self) -> None:
        # Partner decision 2026-12-10 ("refuse at save"): Rabi al-Awwal (month 3) has 30 days in 1446 and 1447 but 29
        # in 1448 (pinned table), so a 30 Rabi al-Awwal start is refused up front, not at the first 29-day year.
        with self.assertRaises(OverrideRejectedError) as ctx:
            resolve("SA", hijri_fy(3, 30))
        self.assertEqual(ctx.exception.code, "start_date_not_exist")

    def test_day_29_start_holds_in_a_29_day_year(self) -> None:
        s = resolve("SA", hijri_fy(3, 29))
        fy = fiscal_year_containing(s, g(1447, 6, 1))  # the next start, 1448-03-29, is that month's last day
        self.assertEqual((fy.start, fy.end), (g(1447, 3, 29), g(1448, 3, 29) - timedelta(days=1)))

    def test_query_time_check_still_refuses_a_day_the_month_lacks(self) -> None:
        # Defence in depth: settings altered after construction still cannot reach a date that does not exist.
        s = resolve("SA", hijri_fy(3, 29))
        object.__setattr__(s, "start_day", 30)
        with self.assertRaises(CalendarSettingsError) as ctx:
            fiscal_year_containing(s, g(1447, 6, 1))  # needs 1448-03-30, which does not exist
        self.assertEqual(ctx.exception.code, "start_date_not_exist")

    def test_day_31_refused_when_settings_are_built(self) -> None:
        # No Umm al-Qura month has 31 days, so it is refused up front.
        with self.assertRaises(OverrideRejectedError) as ctx:
            resolve("SA", hijri_fy(1, 31))
        self.assertEqual(ctx.exception.code, "start_date_not_exist")

    def test_every_month_has_29_days_in_some_year_and_never_more_than_30(self) -> None:
        # Backs the settings bound: day 29 exists in every year of every month, day 30 is missing in some year of
        # every month, and no month has 31 days.
        years = range(MIN_HIJRI_YEAR, 1501)
        for m in range(1, 13):
            with self.subTest(month=m):
                lengths = {Hijri(y, m, 1).month_length() for y in years}
                self.assertEqual(lengths, {HIJRI_START_MAX_DAY, HIJRI_START_MAX_DAY + 1})


class TestHijriDay30(unittest.TestCase):
    """Partner decision 2026-12-10: a Hijri start on day 30 is refused when settings are built, through every
    entry point; day 29 is accepted. Gregorian starts are unchanged."""

    def test_day_30_refused_for_every_month_through_every_entry_point(self) -> None:
        for m in range(1, 13):
            with self.subTest(month=m, entry="resolve_fiscal_year_settings"), \
                    self.assertRaises(OverrideRejectedError) as ctx:
                resolve("SA", hijri_fy(m, 30))
            self.assertEqual(ctx.exception.code, "start_date_not_exist")
            # The framework refuses day 30 first; a resolved pack changed afterwards is still refused here.
            pack = resolve_country_pack("SA", PACKS_DIR, hijri_fy(m, 29), version="0.1.0", environment="test")
            pack["locale"]["fiscalYear"]["startDay"] = 30
            with self.subTest(month=m, entry="fiscal_year_settings_from_pack"), \
                    self.assertRaises(CalendarSettingsError) as ctx:
                fiscal_year_settings_from_pack(pack, hijri_fy(m, 30))
            self.assertEqual(ctx.exception.code, "start_date_not_exist")
            with self.subTest(month=m, entry="FiscalYearSettings"), self.assertRaises(CalendarSettingsError) as ctx:
                settings(year_type="hijri", start_explicit=True, start_month=m, start_day=30)
            self.assertEqual(ctx.exception.code, "start_date_not_exist")

    def test_day_29_accepted_for_every_month_through_every_entry_point(self) -> None:
        for m in range(1, 13):
            with self.subTest(month=m):
                via_resolve = resolve("SA", hijri_fy(m, 29))
                pack = resolve_country_pack("SA", PACKS_DIR, hijri_fy(m, 29), version="0.1.0", environment="test")
                self.assertEqual(fiscal_year_settings_from_pack(pack, hijri_fy(m, 29)), via_resolve)
                direct = settings(year_type="hijri", start_explicit=True, start_month=m, start_day=29)
                self.assertEqual((direct.start_month, direct.start_day), (m, 29))
                self.assertEqual((via_resolve.year_type, via_resolve.start_month, via_resolve.start_day),
                                 ("hijri", m, 29))

    def test_gregorian_day_30_and_31_unchanged(self) -> None:
        for month, day in ((4, 30), (1, 30), (1, 31), (12, 31)):
            with self.subTest(month=month, day=day):
                s = resolve("SA", {"fiscalYear": {"startMonth": month, "startDay": day}})
                self.assertEqual(fiscal_year_containing(s, date(2026, month, day)).start, date(2026, month, day))
        settings(start_month=4, start_day=30)  # direct construction too


class TestFrameworkAndModuleAgree(unittest.TestCase):
    """The two settings checks live in the framework; this module keeps its own for hand-built input."""

    def test_same_starts_accepted_by_both(self) -> None:
        pack = resolve_country_pack("SA", PACKS_DIR, None, version="0.1.0", environment="test")
        for year_type in ("gregorian", "hijri"):
            for month in range(1, 13):
                for day in range(1, 32):
                    company = {"fiscalYear": {"type": year_type, "startMonth": month, "startDay": day}}
                    codes = []
                    for call in (lambda: resolve("SA", company),
                                 lambda: fiscal_year_settings_from_pack(
                                     {**pack, "locale": {**pack["locale"], **company}}, company)):
                        try:
                            call()
                            codes.append(None)
                        except (OverrideRejectedError, CalendarSettingsError) as exc:
                            codes.append(exc.code)
                    with self.subTest(company=company):
                        self.assertEqual(codes[0], codes[1])

    def test_module_refuses_a_hijri_start_the_company_did_not_choose(self) -> None:
        pack = resolve_country_pack("SA", PACKS_DIR, hijri_fy(1, 1), version="0.1.0", environment="test")
        for partial in ({}, {"startMonth": 1}, {"startDay": 1}):
            with self.subTest(partial=partial), self.assertRaises(CalendarSettingsError) as ctx:
                fiscal_year_settings_from_pack(pack, {"fiscalYear": {"type": "hijri", **partial}})
            self.assertEqual(ctx.exception.code, "hijri_start_not_explicit")


class TestHijriRefusals(unittest.TestCase):
    def test_type_only_inherits_the_pack_start_and_is_refused(self) -> None:
        with self.assertRaises(OverrideRejectedError) as ctx:
            resolve("SA", {"fiscalYear": {"type": "hijri"}})
        self.assertEqual(ctx.exception.code, "hijri_start_not_explicit")

    def test_month_or_day_only_is_refused(self) -> None:
        for partial in ({"startMonth": 9}, {"startDay": 1}):
            with self.subTest(partial=partial), self.assertRaises(OverrideRejectedError) as ctx:
                resolve("SA", {"fiscalYear": {"type": "hijri", **partial}})
            self.assertEqual(ctx.exception.code, "hijri_start_not_explicit")

    def test_markets_that_allow_only_gregorian_refuse_hijri_in_the_framework(self) -> None:
        for cc in ("AE", "EG", "QA"):
            with self.subTest(cc=cc), self.assertRaises(OverrideRejectedError):
                resolve(cc, hijri_fy(9, 1))

    def test_before_1365_refused(self) -> None:
        s = resolve("SA", hijri_fy(1, 1))
        self.assertEqual(fiscal_year_containing(s, g(MIN_HIJRI_YEAR, 1, 1)).start_year, MIN_HIJRI_YEAR)
        for day in (g(MIN_HIJRI_YEAR, 1, 1) - timedelta(days=1), g(1343, 1, 1)):
            with self.subTest(day=day), self.assertRaises(CalendarSettingsError) as ctx:
                fiscal_year_containing(s, day)
            self.assertEqual(ctx.exception.code, "hijri_before_supported_year")

    def test_fiscal_year_that_began_before_1365_refused(self) -> None:
        s = resolve("SA", hijri_fy(7, 1))
        with self.assertRaises(CalendarSettingsError) as ctx:
            fiscal_year_containing(s, g(MIN_HIJRI_YEAR, 3, 1))  # its year began on 1364-07-01
        self.assertEqual(ctx.exception.code, "hijri_before_supported_year")
        self.assertEqual(fiscal_year_containing(s, g(MIN_HIJRI_YEAR, 7, 1)).start_year, MIN_HIJRI_YEAR)

    def test_outside_the_table_fails_closed(self) -> None:
        s = resolve("SA", hijri_fy(7, 1))
        # 1500-07-01 needs a 1501 boundary; 2100 and 1900 are outside the table's Gregorian range.
        for day in (g(1500, 7, 1), date(2100, 1, 1), date(1900, 1, 1)):
            with self.subTest(day=day), self.assertRaises(CalendarSettingsError) as ctx:
                fiscal_year_containing(s, day)
            self.assertEqual(ctx.exception.code, "calendar_range")
        self.assertEqual(fiscal_year_containing(s, g(1500, 6, 1)).start_year, 1499)


class TestOverrideShapes(unittest.TestCase):
    """Round-1 review H1 and M1: explicitness comes from the company's own nested `fiscalYear` object."""

    def test_dotted_keys_refused(self) -> None:
        cases = (
            ("SA", {"fiscalYear": {"type": "hijri"}, "fiscalYear.startMonth": 9, "fiscalYear.startDay": 1}),
            ("SA", {"fiscalYear": {"type": "hijri", "startMonth": 9}, "fiscalYear.startDay": 15}),  # mixed nesting
            ("AE", {"fiscalYear.startMonth": 7, "fiscalYear.startDay": 1}),  # Gregorian
            # The type added apart from a carried-over month and day (M1), through the real entry point.
            ("SA", {"fiscalYear": {"startMonth": 7, "startDay": 1}, "fiscalYear.type": "hijri"}),
        )
        for cc, overrides in cases:
            with self.subTest(overrides=overrides), self.assertRaises(OverrideRejectedError) as ctx:
                resolve(cc, overrides)
            self.assertEqual(ctx.exception.code, "invalid_locale_keys")

    def test_resolved_locale_with_an_unknown_key_refused(self) -> None:
        pack = copy.deepcopy(resolve_country_pack("SA", PACKS_DIR, None, version="0.1.0", environment="test"))
        for key in ("fiscalYear.startDay", "extra"):
            bad = copy.deepcopy(pack)
            bad["locale"][key] = 1
            with self.subTest(key=key), self.assertRaises(CalendarSettingsError) as ctx:
                fiscal_year_settings_from_pack(bad, None)
            self.assertEqual(ctx.exception.code, "invalid_locale_keys")

    def test_company_locale_that_does_not_match_the_resolved_pack_refused(self) -> None:
        pack = resolve_country_pack("SA", PACKS_DIR, hijri_fy(9, 1), version="0.1.0", environment="test")
        for other, code in ((hijri_fy(9, 15), "fiscal_year_override_mismatch"),
                            ({"fiscalYear": {"type": "hijri", "startMonth": 9.0, "startDay": 1}},
                             "fiscal_year_override_mismatch"),
                            ({"fiscalYear.startDay": 1}, "invalid_locale_keys"),
                            ({"fiscalYear": "hijri"}, "invalid_company_locale"),
                            ([], "invalid_company_locale")):
            with self.subTest(other=other), self.assertRaises(CalendarSettingsError) as ctx:
                fiscal_year_settings_from_pack(pack, other)
            self.assertEqual(ctx.exception.code, code)

    def test_explicit_is_read_from_the_company_locale_not_the_bookkeeping(self) -> None:
        # The framework lists the company's start in appliedOverrides; without the company locale it is not explicit.
        company = {"fiscalYear": {"startMonth": 7, "startDay": 1}}
        pack = resolve_country_pack("AE", PACKS_DIR, company, version="0.1.0", environment="test")
        self.assertTrue(fiscal_year_settings_from_pack(pack, company).start_explicit)
        self.assertFalse(fiscal_year_settings_from_pack(pack, None).start_explicit)

    def test_resolved_hijri_pack_without_the_company_locale_refused(self) -> None:
        pack = resolve_country_pack("SA", PACKS_DIR, hijri_fy(9, 1), version="0.1.0", environment="test")
        with self.assertRaises(CalendarSettingsError) as ctx:
            fiscal_year_settings_from_pack(pack, None)
        self.assertEqual(ctx.exception.code, "hijri_start_not_explicit")

    def test_month_and_day_without_the_hijri_type_alongside_do_not_count(self) -> None:
        # A pack whose default type is Hijri (none ships one; simulated) and a company month and day set without
        # `type: hijri` in the same object, e.g. a Gregorian 1 July carried over: not an explicit Hijri start.
        company = {"fiscalYear": {"startMonth": 7, "startDay": 1}}
        pack = copy.deepcopy(resolve_country_pack("SA", PACKS_DIR, company, version="0.1.0", environment="test"))
        pack["locale"]["fiscalYear"]["type"] = "hijri"
        with self.assertRaises(CalendarSettingsError) as ctx:
            fiscal_year_settings_from_pack(pack, company)
        self.assertEqual(ctx.exception.code, "hijri_start_not_explicit")


class TestEntryPointGates(unittest.TestCase):
    """The new entry point passes the framework's gates through (round-1 review M4)."""

    def test_production_is_the_default_and_refuses_unverified_packs(self) -> None:
        for cc in MARKETS:
            with self.subTest(cc=cc), self.assertRaises(PackValidationError):
                resolve_fiscal_year_settings(cc, PACKS_DIR, None, version="0.1.0")

    def test_unpinned_call_refused(self) -> None:
        with self.assertRaises(PackNotFoundError):
            resolve_fiscal_year_settings("SA", PACKS_DIR, None, environment="test")

    def test_unknown_environment_refused(self) -> None:
        with self.assertRaises(CountryPackError) as ctx:
            resolve_fiscal_year_settings("SA", PACKS_DIR, None, version="0.1.0", environment="prod")
        self.assertIs(type(ctx.exception), CountryPackError)


class TestDirectConstructionAndInputs(unittest.TestCase):
    def test_hijri_settings_without_explicit_start_refused(self) -> None:
        with self.assertRaises(CalendarSettingsError) as ctx:
            settings(year_type="hijri", start_month=9, start_day=1)
        self.assertEqual(ctx.exception.code, "hijri_start_not_explicit")

    def test_invalid_values_refused(self) -> None:
        cases = (
            (dict(year_type="islamic"), "invalid_fiscal_year_type"),
            (dict(start_month=True), "invalid_fiscal_year_start"),
            (dict(start_day="1"), "invalid_fiscal_year_start"),
            (dict(start_explicit=1), "invalid_fiscal_year_start"),
            (dict(start_month=13), "start_date_not_exist"),
            (dict(start_day=0), "start_date_not_exist"),
            (dict(year_type="hijri", start_explicit=True, start_month=13), "start_date_not_exist"),
            (dict(year_type="hijri", start_explicit=True, start_day=0), "start_date_not_exist"),
            (dict(year_type="hijri", start_explicit=True, start_day=30), "start_date_not_exist"),
            (dict(year_type="hijri", start_explicit=True, start_day=31), "start_date_not_exist"),
            (dict(start_month=10 ** 100), "start_date_not_exist"),  # OverflowError, coded
            (dict(year_type="hijri", start_explicit=True, start_month=10 ** 100), "start_date_not_exist"),
            (dict(year_type=StrEq("gregorian")), "invalid_fiscal_year_type"),
            (dict(country_code=None), "invalid_fiscal_year_settings"),
            (dict(pack_id=StrEq("sa")), "invalid_fiscal_year_settings"),
            (dict(pack_version=b"0.1.0"), "invalid_fiscal_year_settings"),
            (dict(evidence_status=None), "invalid_evidence_status"),
            (dict(evidence_status="verified"), "invalid_evidence_status"),
            (dict(evidence_status=StrEq("unverified")), "invalid_evidence_status"),
        )
        for kw, code in cases:
            with self.subTest(kw=kw), self.assertRaises(CalendarSettingsError) as ctx:
                settings(**kw)
            self.assertEqual(ctx.exception.code, code)

    def test_direct_construction_carries_evidence_status(self) -> None:
        for status in ("verified_official", "secondary", "unverified"):
            with self.subTest(status=status):
                fy = fiscal_year_containing(settings(evidence_status=status), date(2026, 6, 15))
                self.assertEqual(fy.evidence_status, status)

    def test_non_date_input_refused(self) -> None:
        s = resolve("SA")
        for bad in (datetime(2026, 6, 15), "2026-06-15", None):
            with self.subTest(bad=bad), self.assertRaises(CalendarSettingsError) as ctx:
                fiscal_year_containing(s, bad)  # type: ignore[arg-type]
            self.assertEqual(ctx.exception.code, "invalid_date")

    def test_non_settings_input_refused(self) -> None:
        with self.assertRaises(CalendarSettingsError) as ctx:
            fiscal_year_containing({"year_type": "gregorian"}, date(2026, 6, 15))  # type: ignore[arg-type]
        self.assertEqual(ctx.exception.code, "invalid_fiscal_year_settings")

    def test_same_input_same_output(self) -> None:
        s = resolve("SA", hijri_fy(9, 1))
        self.assertEqual(fiscal_year_containing(s, date(2026, 12, 10)), fiscal_year_containing(s, date(2026, 12, 10)))


class TestSource(unittest.TestCase):
    SOURCE = Path(__file__).resolve().parents[1] / "fiscal_year.py"

    def test_no_lunar_or_calendar_arithmetic_constants(self) -> None:
        # The CMP-023 scan (test_company_calendar.py, TestSource) reads only settings.py, so this file is scanned
        # here. Month lengths, year lengths and leap rules come from the library; the extra literal is the Q-145
        # floor. The largest Hijri start day comes from the country pack loader (checked against the table in TestHijri).
        allowed = {0, 1, MIN_HIJRI_YEAR}
        self.assertEqual(literal_numbers(self.SOURCE.read_text(encoding="utf-8")) - allowed, set())
        self.assertEqual(literal_numbers("a = 29\nb = 354.37\nc = True\nd = 1"), {29, 354.37, 1})  # the scan works

    def test_no_model_network_or_clock_use(self) -> None:
        text = self.SOURCE.read_text(encoding="utf-8")
        for banned in ("import requests", "urllib", "socket", "anthropic", "openai", ".today(", ".now(", "random",
                       "time.time(", "utcnow(", "os.environ"):
            with self.subTest(banned=banned):
                self.assertNotIn(banned, text)


if __name__ == "__main__":
    unittest.main()
