# Session log: qa-025-drop-model-review

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: QA-025

## Summary
Removed the model review from the QA-025 screen-PR gate; `tier1=ok` now means the PR is screen-only and every deterministic check passed.

## Files touched
- scripts/screen_pr_review.py: model call, prompt building, delimiter defang and reply parsing removed; no secret, model variable, network call or PR title/body input left. Kept: allow-list, substring and content denies, removed-line denies, hunk-state parser, binary blocking, `--no-renames`, oversize diff blocks (`MAX_DIFF`, rule `diff-too-large`), output escaping, `tier1` and `tier1_sha`, crash fails closed.
- scripts/tests/test_screen_pr_review.py: model tests removed; added an oversize-diff test, an end-to-end `tier1=ok` test without a model, and a guard that the script and workflow carry no key, model variable, network client or Environment. 72 tests.
- .github/workflows/screen-pr-review.yml: `environment: qa025-review`, `QA025_REVIEW_API_KEY`, `QA025_REVIEW_MODEL`, `PR_TITLE` and `PR_BODY` removed; trust comment updated. Base script via `git show` into `$RUNNER_TEMP`, `python3 -I`, and the no-result fallback to `tier1=no` unchanged.
- docs/PLAN.md: QA-025 row says deterministic checks only.

## Decisions
- Eldon's decision of 2026-12-04: drop the model step. Only a free key was available, and that tier may use and human-review submitted diffs; the default model name was also invalid. The gate continues on deterministic checks only.
- ADR-0076 item 22 (Proposed) requires only that QA-025 ran on the head commit and reported `tier1=ok`; it names no model, so no ADR text conflicts. ADR-0035 requires a second-model review for Tier 2, not Tier 1. Consequence for the founders: a screen PR that passes becomes Tier 1, and no reviewer reads its logic or accessibility before merge (Tier 1 is skimmed afterwards).

## Tokens or cost
Unknown.

## Next step
The partner's review of PR 463; then a live run on a screen PR before QA-025 is `done`. The `qa025-review` Environment and its key are no longer needed. Open question still stands: PRs that also edit docs/PLAN.md are never screen-only under this allow-list.
