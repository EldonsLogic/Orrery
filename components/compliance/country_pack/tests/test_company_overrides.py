"""A company setting is applied or refused, never silently ignored (CMP-025, docs/specs/company-fiscal-year.md)."""

from __future__ import annotations

import copy
from pathlib import Path
import unittest

from components.compliance.country_pack import OverrideRejectedError, load_country_pack, resolve_country_pack
from components.compliance.country_pack.loader import HIJRI_START_MAX_DAY, _apply_company_overrides

PACKS_DIR = Path(__file__).resolve().parents[1] / "packs"
MARKETS = ("SA", "AE", "EG", "QA")


class _AnyKey(str):
    """A str subclass that claims to hold no dot; the exact type check must refuse it."""

    def __contains__(self, item: object) -> bool:
        return False


def resolve(country: str, overrides: dict | None) -> dict:
    return resolve_country_pack(country, PACKS_DIR, overrides, version="0.1.0", environment="test")


def fiscal(**values) -> dict:
    return {"fiscalYear": values}


class _Case(unittest.TestCase):
    def assert_refused(self, code: str | None, call, *args) -> OverrideRejectedError:
        with self.assertRaises(OverrideRejectedError) as ctx:
            call(*args)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception


class TestOverrideKeys(_Case):
    def test_dotted_top_level_key_refused_in_every_market(self) -> None:
        cases = (
            {"fiscalYear.startDay": 15},
            {"workingTime.hours.from": "01:00"},
            {"week.weekendDays": ["mon"]},
            {"calendar.primary": "hijri_umm_al_qura"},
            {"holidays.overrides": []},
            {"fiscalYear.foo": 1},  # an unknown name behind an allowed one
            {"fiscalYear": {"startMonth": 7}, "fiscalYear.startDay": 1},  # mixed with the nested form
            {"numberSystem": "western", "timezone.": "Asia/Dubai"},
        )
        for country in MARKETS:
            for overrides in cases:
                with self.subTest(country=country, overrides=overrides):
                    self.assert_refused("invalid_locale_keys", resolve, country, overrides)

    def test_dotted_nested_key_refused(self) -> None:
        for overrides in ({"workingTime": {"hours.from": "01:00"}}, {"fiscalYear": {"start.Day": 1}}):
            with self.subTest(overrides=overrides):
                self.assert_refused("invalid_locale_keys", resolve, "SA", overrides)

    def test_dotted_locked_key_still_refused(self) -> None:
        for overrides in ({"tax.vatSupported": False}, {"holidays.calendarRef": {"id": "ae.holidays"}}):
            with self.subTest(overrides=overrides):
                self.assert_refused("invalid_locale_keys", resolve, "SA", overrides)

    def test_unknown_key_refused_even_when_the_pack_policy_lists_it(self) -> None:
        pack = load_country_pack("SA", PACKS_DIR, "0.1.0", environment="test")
        pack["overridesPolicy"]["overridablePaths"].append("foo")
        for overrides in ({"foo": 1}, {"foo": {"bar": 1}}):
            with self.subTest(overrides=overrides):
                self.assert_refused("invalid_locale_keys", _apply_company_overrides, pack, overrides)
                self.assert_refused("invalid_locale_keys", resolve, "SA", overrides)

    def test_every_refused_path_is_listed(self) -> None:
        exc = self.assert_refused(
            "invalid_locale_keys", resolve, "SA", {"tax": {"vatSupported": False}, "foo": 1, "currency": "USD"}
        )
        self.assertEqual(len(exc.errors), 3)
        self.assertIn("'tax.vatSupported' is a locked setting", exc.errors[0])
        self.assertIn("'foo' is not a locale setting", exc.errors[1])

    def test_locked_and_not_overridable_paths_keep_their_own_refusal(self) -> None:
        exc = self.assert_refused(None, resolve, "SA", {"tax": {"vatSupported": False}})
        self.assertIn("is a locked setting", str(exc))
        exc = self.assert_refused(None, resolve, "SA", {"holidays": {"announcedDates": []}})
        self.assertIn("is not in pack overridablePaths", str(exc))

    def test_key_that_is_not_exactly_a_string_refused(self) -> None:
        for key in ("", 1, None, _AnyKey("fiscalYear.startDay"), _AnyKey("timezone")):
            with self.subTest(key=key):
                self.assert_refused("invalid_locale_keys", resolve, "SA", {key: "Asia/Dubai"})

    def test_nested_settings_still_apply(self) -> None:
        for country in MARKETS:
            with self.subTest(country=country):
                resolved = resolve(country, {"workingTime": {"hours": {"from": "07:00"}}, **fiscal(startMonth=7)})
                self.assertEqual(resolved["locale"]["workingTime"]["hours"]["from"], "07:00")
                self.assertEqual(resolved["locale"]["fiscalYear"],
                                 {"type": "gregorian", "startMonth": 7, "startDay": 1})
                self.assertEqual(resolved["appliedOverrides"], ["fiscalYear.startMonth", "workingTime.hours.from"])
                self.assertEqual(set(resolved["locale"]), set(resolve(country, None)["locale"]))


class TestFiscalYearStart(_Case):
    def test_hijri_year_without_the_company_start_refused(self) -> None:
        for values in ({}, {"startMonth": 9}, {"startDay": 1}):
            with self.subTest(values=values):
                self.assert_refused("hijri_start_not_explicit", resolve, "SA", fiscal(type="hijri", **values))

    def test_pack_default_is_never_the_company_hijri_start(self) -> None:
        # No shipped pack defaults to a Hijri year; simulated here.
        pack = load_country_pack("SA", PACKS_DIR, "0.1.0", environment="test")
        pack["localeDefaults"]["fiscalYear"]["type"] = "hijri"
        for overrides in (None, {"timezone": "Asia/Dubai"}, fiscal(type="hijri"), fiscal(startMonth=7, startDay=1)):
            with self.subTest(overrides=overrides):
                self.assert_refused("hijri_start_not_explicit", _apply_company_overrides, pack, overrides)
        chosen = fiscal(type="hijri", startMonth=9, startDay=1)
        self.assertEqual(_apply_company_overrides(pack, chosen)["locale"]["fiscalYear"], chosen["fiscalYear"])

    def test_hijri_start_day(self) -> None:
        for month in range(1, 13):
            values = {"type": "hijri", "startMonth": month}
            with self.subTest(month=month):
                resolved = resolve("SA", fiscal(startDay=HIJRI_START_MAX_DAY, **values))
                self.assertEqual(resolved["locale"]["fiscalYear"]["startDay"], 29)
                for day in (30, 31):
                    self.assert_refused("start_date_not_exist", resolve, "SA", fiscal(startDay=day, **values))

    def test_gregorian_start_must_exist_in_every_year(self) -> None:
        last_day = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}
        for month, last in last_day.items():
            for day in range(1, 32):
                with self.subTest(month=month, day=day):
                    overrides = fiscal(startMonth=month, startDay=day)
                    if day <= last:
                        self.assertEqual(resolve("QA", overrides)["locale"]["fiscalYear"]["startDay"], day)
                    else:
                        self.assert_refused("start_date_not_exist", resolve, "QA", overrides)

    def test_merged_start_is_checked_not_only_the_override(self) -> None:
        pack = load_country_pack("SA", PACKS_DIR, "0.1.0", environment="test")
        pack["localeDefaults"]["fiscalYear"]["startDay"] = 31
        self.assert_refused("start_date_not_exist", _apply_company_overrides, copy.deepcopy(pack),
                            fiscal(startMonth=4))
        self.assertEqual(_apply_company_overrides(pack, None)["locale"]["fiscalYear"]["startDay"], 31)

    def test_type_the_pack_does_not_allow_keeps_its_own_refusal(self) -> None:
        for country in ("AE", "EG", "QA"):
            with self.subTest(country=country):
                exc = self.assert_refused(None, resolve, country, fiscal(type="hijri"))
                self.assertIn("not in allowed types", str(exc))


if __name__ == "__main__":
    unittest.main()
