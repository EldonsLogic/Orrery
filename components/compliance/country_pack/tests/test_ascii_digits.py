"""Pack versions and times of day take ASCII digits only (CMP-046). `\\d` also matches other digit scripts, and `int()`
reads them, so `0.1٢.0` would sort as 0.12.0."""

from __future__ import annotations

import json
import unittest

from jsonschema import Draft202012Validator

from components.compliance.country_pack.loader import SCHEMA_PATH, SEMVER_RE, _semver_key

SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
VERSIONS_OK = ("0.1.0", "10.20.30-rc.1+b5")
# Arabic-Indic digits after an ASCII digit in each part; Arabic-Indic 1 and Extended Arabic-Indic 1 alone.
VERSIONS_BAD = ("1\u0660.0.0", "0.1\u0662.0", "0.0.1\u0660", "\u0661.0.0", "0.\u06f1.0")
TIMES_OK = ("09:30",)
TIMES_BAD = ("0\u0669:30", "09:3\u0660")  # Arabic-Indic 9 in the hour, Arabic-Indic 0 in the minute


def _validator(name: str) -> Draft202012Validator:
    return Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": f"#/$defs/{name}"})


class TestAsciiDigits(unittest.TestCase):
    def test_version_and_time_take_ascii_digits_only(self) -> None:
        semver, time_of_day = _validator("semver"), _validator("timeOfDay")
        for value in VERSIONS_OK:
            with self.subTest(value=value):
                self.assertTrue(semver.is_valid(value))
                self.assertIsNotNone(SEMVER_RE.match(value))
                self.assertIsNotNone(_semver_key(value))
        for value in VERSIONS_BAD:
            with self.subTest(value=value):
                self.assertFalse(semver.is_valid(value))
                self.assertIsNone(SEMVER_RE.match(value))
                self.assertIsNone(_semver_key(value))
        for value in TIMES_OK:
            with self.subTest(value=value):
                self.assertTrue(time_of_day.is_valid(value))
        for value in TIMES_BAD:
            with self.subTest(value=value):
                self.assertFalse(time_of_day.is_valid(value))


if __name__ == "__main__":
    unittest.main()
