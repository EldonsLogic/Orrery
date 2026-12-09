# Session log: qa-025-screen-first-pass

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / Sonnet 5.5 (Claude)
Plan IDs: QA-025

## Summary
Built the QA-025 first-pass review for screen-only PRs: path allow-list, i18n check, token check and a model-review step that skips cleanly until the founder adds the API secret. Stacked on PR 392 (base gov-078-module-scope).

## Files touched
- scripts/screen_pr_review.py: the checks and model step
- scripts/tests/test_screen_pr_review.py: tests with a stub model (no key needed)
- .github/workflows/screen-pr-review.yml: job; runs the script from the base commit
- docs/PLAN.md: QA-025 set to doing

## Decisions
- Secret name QA025_REVIEW_API_KEY, optional variable QA025_REVIEW_MODEL; default reviewer is a Gemini model (a different family from Claude and Codex authors). Reviewer script runs from the base checkout so a PR cannot edit its own reviewer. Model failure or unparseable reply blocks (fail closed); missing secret skips with a notice.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Eldon creates the API key with the provider and adds it as repository secret QA025_REVIEW_API_KEY; retarget this PR to main after PR 392 merges; flip QA-025 to done after the first live run. Then WEB-031..035 can use Tier 1 if screen-only.
