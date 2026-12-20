"""The package exports the fiscal-year names (CMP-025)."""

from __future__ import annotations

import unittest

from components.compliance import company_calendar
from components.compliance.company_calendar import fiscal_year

NAMES = (
    "FiscalYear",
    "FiscalYearSettings",
    "fiscal_year_containing",
    "fiscal_year_settings_from_pack",
    "resolve_fiscal_year_settings",
)


class FiscalYearExportTests(unittest.TestCase):
    def test_package_exports_the_fiscal_year_names(self):
        for name in NAMES:
            with self.subTest(name=name):
                self.assertIn(name, company_calendar.__all__)
                self.assertIs(getattr(company_calendar, name), getattr(fiscal_year, name))


if __name__ == "__main__":
    unittest.main()
