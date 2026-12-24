# Session log: web-062-demo-figures

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-062

## Summary
Cut "records and figures of the practice company" out of the demo branch into its own pull request on `qa-009-practice-company` (#928).

## Files touched
- From `web-062-online-service` at 2cb9d67a41bf4b44169fd8560608260f460e5b20, copied as they are: services/studio/practice/records.py,
  services/studio/practice/figures.py, services/studio/tests/test_practice_records.py, and the logs web-062-practice-records and web-062-practice-figures.
- services/studio/tests/test_practice_figures.py: the same, without `test_every_amount_has_a_name_that_says_which_side_of_vat_it_is_on`,
  which reads page texts that come with the practice pages and follows with them.
- The two copied logs also describe web files of the demo branch; those come in later pull requests.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
WEB-062: move the PR base to `main` once #928 is merged; review by another model, then the walkthrough.

## Checks
- `python3 -m pytest services/studio/tests/test_practice_records.py services/studio/tests/test_practice_figures.py` (2 workers).
- `git diff --check`, scripts/check_docs.py, scripts/scan_secrets.py, scripts/check_repo_hygiene.py. The full suites run on GitHub.
