# Session log: cmp-025-exports-links

Date: 2026-12-19
Author: partner
Tool and model: claude-code / sonnet-5.5
Plan IDs: CMP-025

## Summary
The fiscal-year names are exported from the calendar package, and the cross-links and licence line left after #815, #854 and #855 are in.

## Files touched
- components/compliance/company_calendar/__init__.py: exports five fiscal-year names; docstring names CMP-025
- components/compliance/company_calendar/tests/test_exports.py: new import test for those names
- docs/specs/company-calendar-settings.md: link to the fiscal-year spec; removed "not on main yet" for fiscal_year.py
- docs/specs/company-fiscal-year.md: section 8 now lists only the Blueprint schema half as open
- docs/architecture/calendars-and-locale.md: link to the fiscal-year spec
- docs/compliance/country-pack-framework.md: section 3 now describes the key and fiscal-year-start refusals already in the loader
- docs/legal/licence-register.md: hijridate row also names the CMP-024 and CMP-025 uses

## Decisions
- None. No behaviour, rule or legal statement changed.
- One sentence differs from the planned text: a locked top-level key (such as `tax`) is refused as locked, without `invalid_locale_keys`, so the framework doc says so. It also says an empty object gets `invalid_company_locale` (both probed on the SA and AE packs).

## Checks
- company_calendar suite: 188 tests OK (Python 3.12 virtual environment outside the repo).

## Tokens or cost
Unknown.

## Next step
CMP-025 stays `doing`: the Blueprint schema half is left (contract change with its own security review).
