"""A company setting is applied or refused, never silently ignored (CMP-025, docs/specs/company-fiscal-year.md)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from components.compliance.country_pack import (
    OverrideRejectedError,
    PackValidationError,
    load_country_pack,
    resolve_country_pack,
    validate_pack,
)
from components.compliance.country_pack.loader import HIJRI_START_MAX_DAY, _apply_company_overrides

PACKS_DIR = Path(__file__).resolve().parents[1] / "packs"
MARKETS = ("SA", "AE", "EG", "QA")


class _AnyKey(str):
    """A str subclass that claims to hold no dot; the exact type check must refuse it."""

    def __contains__(self, item: object) -> bool:
        return False


class _HiddenKeys(dict):
    """A dict whose iteration names keys that its items do not hold."""

    def __iter__(self):
        return iter(("type", "startMonth", "startDay"))


LABELS = {"ar": "عطلة", "en": "Day off"}
ADD = {"action": "add", "date": "2026-12-31", "labels": LABELS}
PERIOD = {"id": "summer", "labels": LABELS, "rule": "fixed_dates", "gregorianFrom": "2026-07-01",
          "gregorianTo": "2026-08-31", "hours": {"from": "08:00", "to": "14:00"}}


def deep(levels: int) -> object:
    val: object = "x"
    for _ in range(levels):
        val = {"n": val}
    return val


def deep_tuple(levels: int) -> tuple:
    val: tuple = ()
    for _ in range(levels):
        val = (val,)
    return val


def holidays(*entries) -> dict:
    return {"holidays": {"overrides": list(entries)}}


def periods(*entries) -> dict:
    return {"workingTime": {"reducedPeriods": list(entries)}}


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

    def test_empty_key_refused_at_any_depth(self) -> None:
        for overrides in ({"fiscalYear": {"": 1}}, {"workingTime": {"hours": {"": "08:00"}}}, holidays({**ADD, "": 1})):
            with self.subTest(overrides=overrides):
                self.assert_refused("invalid_locale_keys", resolve, "SA", overrides)

    def test_key_inside_a_list_entry_refused(self) -> None:
        for key in ("fiscalYear.startDay", "en.", "", 1, None, _AnyKey("fr")):
            for overrides in (
                holidays({**ADD, key: "x"}),
                holidays({**ADD, "labels": {**LABELS, key: "x"}}),
                periods({**PERIOD, key: "x"}),
                periods({**PERIOD, "labels": {**LABELS, key: "x"}}),
                periods({**PERIOD, "hours": {**PERIOD["hours"], key: "x"}}),
            ):
                with self.subTest(overrides=overrides):
                    self.assert_refused("invalid_locale_keys", resolve, "SA", overrides)

    def test_list_settings_still_apply(self) -> None:
        overrides = {**holidays(ADD, {"action": "remove", "date": "2026-09-23", "reason": ""},
                                {"action": "move", "date": "2026-02-22", "movedTo": "2026-02-23"}), **periods(PERIOD)}
        given = copy.deepcopy(overrides)
        resolved = resolve("SA", overrides)
        self.assertEqual(overrides, given)
        self.assertEqual(resolved["appliedOverrides"], ["holidays.overrides", "workingTime.reducedPeriods"])
        self.assertEqual(resolved["locale"]["holidays"]["overrides"], given["holidays"]["overrides"])
        self.assertEqual(resolved["locale"]["workingTime"]["reducedPeriods"], [PERIOD])
        resolved["locale"]["holidays"]["overrides"][0]["labels"]["en"] = "changed"  # a copy, never the caller's object
        self.assertEqual(overrides, given)
        self.assertEqual(resolve("SA", periods())["locale"]["workingTime"]["reducedPeriods"], [])

    def test_refused_text_is_safe_to_log(self) -> None:
        for bad in ("a\nERROR forged", "a\r", "\x1b[31m", "\u202eabc", "\u2028", "\ud800", "k" * 10_000, "\n" * 10_000):
            for overrides in (
                {bad: 1},
                {f"{bad}.x": 1},
                {"week": {bad: 1}},
                {"tax": {bad: 1}},
                {"week": {bad: {}}},
                holidays({**ADD, f"{bad}.x": 1}),
                holidays({**ADD, "labels": {**LABELS, bad: "x"}}),
                periods({**PERIOD, bad: 1}),
                {"timezone": bad},
                fiscal(type=bad),
                {"workingTime": {"hours": {"from": bad, "to": ""}}},
            ):
                with self.subTest(bad=bad[:20], overrides=str(overrides)[:80]):
                    with self.assertRaises(OverrideRejectedError) as ctx:
                        resolve("SA", overrides)
                    for text in (str(ctx.exception), *ctx.exception.errors):
                        self.assertTrue(text.isprintable(), ascii(text))
                        self.assertLessEqual(len(text), 300)
        exc = self.assert_refused("invalid_locale_keys", resolve, "SA", {"إعداد": 1})
        self.assertIn("'إعداد' is not a locale setting", str(exc))  # ordinary text, Arabic included, is unchanged

    def test_nested_settings_still_apply(self) -> None:
        for country in MARKETS:
            with self.subTest(country=country):
                resolved = resolve(country, {"workingTime": {"hours": {"from": "07:00"}}, **fiscal(startMonth=7)})
                self.assertEqual(resolved["locale"]["workingTime"]["hours"]["from"], "07:00")
                self.assertEqual(resolved["locale"]["fiscalYear"],
                                 {"type": "gregorian", "startMonth": 7, "startDay": 1})
                self.assertEqual(resolved["appliedOverrides"], ["fiscalYear.startMonth", "workingTime.hours.from"])
                self.assertEqual(set(resolved["locale"]), set(resolve(country, None)["locale"]))


class TestOverrideValues(_Case):
    """A malformed value is refused with `invalid_company_locale`, never a raw TypeError or RecursionError."""

    ODD = {
        "null": None, "true": True, "one": 1, "fraction": 1.5, "huge": 10**5000, "empty text": "", "text": "x",
        "empty list": [], "list of null": [None], "list of text": ["x"], "list of lists": [["fri"]],
        "list of objects": [{"a": 1}], "empty object": {}, "object": {"a": 1}, "object of null": {"a": None},
        "tuple": (), "deep tuple": deep_tuple(3000), "set": {"fri"}, "bytes": b"x", "deep object": deep(3000), "deep list": [deep(3000)],
    }
    SETTINGS = ("timezone", "numberSystem", "calendar.primary", "calendar.secondaryDisplay", "week.startDay",
                "week.weekendDays", "workingTime.workDays", "workingTime.hours", "workingTime.hours.from",
                "workingTime.reducedPeriods", "fiscalYear", "fiscalYear.type", "fiscalYear.startMonth",
                "fiscalYear.startDay", "holidays.overrides")
    SECTIONS = ("calendar", "week", "workingTime", "holidays")
    # The only odd values above that are valid where they are put.
    VALID = {("workingTime.reducedPeriods", "empty list"), ("holidays.overrides", "empty list"),
             ("fiscalYear.startMonth", "one"), ("fiscalYear.startDay", "one"),
             ("holiday reason", "empty text"), ("holiday reason", "text")}

    def check(self, place: str, name: str, overrides: dict, code: str | None = "invalid_company_locale") -> None:
        with self.subTest(place=place, value=name):
            if (place, name) in self.VALID:
                resolve("SA", overrides)
            else:
                self.assert_refused(code, resolve, "SA", overrides)

    def test_odd_value_for_a_setting(self) -> None:
        for place in self.SETTINGS:
            for name, value in self.ODD.items():
                for key in reversed(place.split(".")):
                    value = {key: value}
                self.check(place, name, value)

    def test_odd_value_for_a_section(self) -> None:
        for place in self.SECTIONS:
            for name, value in self.ODD.items():
                # An object holds an unknown key of the section, refused as a path the pack does not open.
                self.check(place, name, {place: value}, None if name.startswith("object") else "invalid_company_locale")

    def test_odd_value_in_a_list_entry(self) -> None:
        for name, value in self.ODD.items():
            self.check("holiday entry", name, holidays(value))
            self.check("period entry", name, periods(value))
            for key in ("action", "date", "movedTo", "labels", "reason"):
                self.check(f"holiday {key}", name, holidays({**ADD, key: value}))
            for key in PERIOD:
                self.check(f"period {key}", name, periods({**PERIOD, key: value}))

    def test_null_reduced_periods_refused(self) -> None:
        for country in MARKETS:
            with self.subTest(country=country):
                self.assert_refused("invalid_company_locale", resolve, country, {"workingTime": {"reducedPeriods": None}})

    def test_deep_and_endless_nesting_refused(self) -> None:
        endless: dict = {}
        endless["week"] = endless
        many: list = []
        for _ in range(3000):
            many = [many]
        for overrides in (deep(3000), {"week": deep(3000)}, {"week": {"weekendDays": many}}, holidays(deep(3000)), endless):
            self.assert_refused("invalid_company_locale", resolve, "SA", overrides)

    def test_overrides_that_are_not_an_object(self) -> None:
        for overrides in ([], "", 0, False, [{"timezone": "Asia/Dubai"}]):
            with self.subTest(overrides=overrides):
                self.assert_refused("invalid_company_locale", resolve, "SA", overrides)
        self.assertEqual(resolve("SA", {}), resolve("SA", None))

    def test_time_and_date_text_is_exact(self) -> None:
        # Accepted before, then a plain ValueError when the calendar settings were built, or a changed label key.
        for overrides in (
            {"workingTime": {"hours": {"to": "17:00\n"}}},
            {"workingTime": {"hours": {"to": "1٧:00"}}},
            periods({**PERIOD, "hours": {"from": "08:00", "to": "14:00\n"}}),
            periods({**PERIOD, "id": "summer\n"}),
            holidays({**ADD, "labels": {**LABELS, "en\n": "x"}}),
            holidays({**ADD, "date": 20261231}),
            holidays({**ADD, "date": "20261231"}),
            holidays({**ADD, "date": "2026-02-30"}),
            holidays({**ADD, "labels": {}}),
        ):
            with self.subTest(overrides=overrides):
                self.assert_refused("invalid_company_locale", resolve, "SA", overrides)

    def test_several_kinds_of_refusal_keep_the_key_code(self) -> None:
        for overrides in ({"week": None, "foo": 1}, {"foo": 1, "week": None}):
            with self.subTest(overrides=overrides):
                exc = self.assert_refused("invalid_locale_keys", resolve, "SA", overrides)
                self.assertEqual(len(exc.errors), 2)


class TestPackDefaultStart(_Case):
    def pack(self, **values) -> dict:
        pack = load_country_pack("SA", PACKS_DIR, "0.1.0", environment="test")
        pack["localeDefaults"]["fiscalYear"].update(values)
        return pack

    def test_default_start_that_some_year_lacks_is_refused_at_load(self) -> None:
        for values in (
            {"startMonth": 2, "startDay": 29},
            {"startMonth": 4, "startDay": 31},
            {"type": "hijri", "startMonth": 9, "startDay": 30},
            {"startMonth": 1.0},  # JSON Schema counts 1.0 as an integer
        ):
            with self.subTest(values=values), tempfile.TemporaryDirectory() as tmp:
                pack = self.pack(**values)
                self.assertEqual(len(validate_pack(pack)), 1)
                target = Path(tmp) / "sa" / "0.1.0"
                shutil.copytree(PACKS_DIR / "sa" / "0.1.0", target)
                (target / "pack.json").write_text(json.dumps(pack), encoding="utf-8")
                for call in (load_country_pack, resolve_country_pack):
                    with self.assertRaises(PackValidationError) as ctx:
                        call("SA", Path(tmp), version="0.1.0", environment="test")
                    self.assertEqual(ctx.exception.code, "start_date_not_exist")
                    self.assertIn("localeDefaults.fiscalYear", str(ctx.exception))

    def test_default_start_that_exists_still_loads(self) -> None:
        for values in ({"startMonth": 2, "startDay": 28}, {"type": "hijri", "startMonth": 9, "startDay": 29}):
            with self.subTest(values=values):
                self.assertEqual(validate_pack(self.pack(**values)), [])
        for country in MARKETS:
            with self.subTest(country=country):
                self.assertEqual(validate_pack(load_country_pack(country, PACKS_DIR, "0.1.0", environment="test")), [])

    def test_other_pack_errors_have_no_code(self) -> None:
        pack = self.pack()
        pack["localeDefaults"]["timezone"] = "Mars/Olympus"
        with self.assertRaises(PackValidationError) as ctx:
            _apply_company_overrides(pack)
        self.assertIsNone(ctx.exception.code)


class TestFiscalYearStart(_Case):
    def test_hijri_start_is_read_from_the_settings_not_from_iteration(self) -> None:
        overrides = {"fiscalYear": _HiddenKeys(type="hijri")}
        self.assert_refused("hijri_start_not_explicit", resolve, "SA", overrides)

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

    def test_type_the_pack_does_not_allow_is_refused_first(self) -> None:
        for country in ("AE", "EG", "QA"):
            with self.subTest(country=country):
                exc = self.assert_refused("invalid_company_locale", resolve, country, fiscal(type="hijri"))
                self.assertIn("not in allowed types", str(exc))


if __name__ == "__main__":
    unittest.main()
