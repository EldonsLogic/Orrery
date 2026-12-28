# Session log: web-062-practice-ask-pages-round3

Date: 2026-12-27
Author: eldon
Tool and model: claude-code (claude-opus-5-6)
Plan IDs: WEB-062

## Summary
#1036 at c1f08ca6c (round 12) is taken in by a merge, without a conflict. There an AI's pick of a figure of one side is a button. So the web example "chosen" (an AI picked the question) is a pick of `vat_month` now, which has no side; it was `sales_month`. The pages themselves did not change.

## Files touched
- services/studio/tests/test_practice_ask.py: the pick of the example "chosen"
- web/app/src/components/practice/Ask.fixture.json: written again by `fixture_text`; only "chosen" is different
- this log

## Decisions
- None.

## Checks
- `services/studio`, in three parts, each test once: 4,982 pass (3,043 + 653 + 1,286).
- Web: 3,507 unit tests, 280 of the scripts, 13 of the theme; types, lint, both builds and the bundle check.
- `check_docs`, `check_repo_hygiene`, `check_plan_independence`, `scan_secrets`: clean.

## Limits
- Not checked: a real service behind the pages, a browser, the Arabic by a native speaker.

## Tokens or cost
Unknown.

## Next step
WEB-062: a read of 9945a12f9 to the new head by another model.
