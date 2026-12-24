# Session log: inf-006-tests-every-pr

Date: 2026-12-24
Author: partner
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: INF-006

## Summary
Gap (b) of the INF-006 row: `python-tests` reports on every pull request, so that it can become a required check. Until now a documentation-only or web-only pull request had no result at all, and a required check without a result blocks the merge for ever (ADR-0102).

## Files touched
- `.github/workflows/tests.yml`: no path filter on pull requests. The filter for pushes to main stays. The job itself picks the suites, as before.
- `scripts/tests/test_services_ci_filter.py`: a pull request has no filter and the job no condition; changes to documentation, root notices and web pages select no suite.
- `scripts/tests/test_erp_040_pin_copies.py`: its guard expected the filter in two places; it now expects none on pull requests and the same one on main.
- `.github/workflows/ci.yml`: its header comment follows.
- `docs/security/security-baseline.md`: the Low of Eldon's review of PR #989 (the image scan also reports known vulnerabilities).

## What changes for a pull request
- Documentation-only or web-only: the job now runs, with the connector and engine pin tests only; the MariaDB job of the same workflow (about 40 seconds) runs too.
- Only a README inside a service: that service's suites now run. Before, nothing ran.
- Only an issue template: everything runs, because `.github/` selects every suite. Rare, left as it is.
- With code: no change.

## Next step, for Eldon
After the merge, add `python-tests` to the required checks of the "protect main" ruleset (only he can). A pull request opened earlier with documentation only has no result until its next push, so push or update those first.

## Merged today
PR #989 (guard test on every pull request) as cae39e398, on Eldon's approval at its head.
