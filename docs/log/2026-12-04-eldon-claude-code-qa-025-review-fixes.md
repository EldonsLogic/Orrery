# Session log: qa-025-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: QA-025

## Summary
Applied Eldon's line-by-line (items 1-4, 7-17) and the partner's 15-point review on PR 463 in one push; the gate now fails closed and reports `tier1=ok|no`.

## Files touched
- .github/workflows/screen-pr-review.yml: corrected trust comment (workflow file comes from the PR; workflow PRs are Tier 3); second checkout dropped, base script via `git show` into `$RUNNER_TEMP` and `python3 -I`; job in Environment `qa025-review`; script absent or no result gives `tier1=no` and exit 1; job output `tier1`.
- scripts/screen_pr_review.py: positive allow-list, substring and segment denies, content denies on added lines; `--raw -z`, `--numstat -z`, `--no-renames`, `--no-ext-diff`, `--no-textconv`; per-path diffs parsed by hunk state; binary, symlink, submodule, mode and type changes block; token exemption narrowed to the two generated copies; multi-line JSX text check; truncation blocks; severity blocks unless exactly `note`; empty model variable falls back, model name validated; `::`, backticks, markup and newlines escaped; `tier1=ok` only when screen-only, model ran and nothing blocks; crashes fail closed. A newly added `docs/log/*.md` is allowed, since every PR must add one.
- scripts/tests/test_screen_pr_review.py: 65 tests (screen paths are ASCII only, so homoglyph and space names are not screen-only; `import.meta.env` is a content deny), one or more regression tests per bypass, token parity test against `web/scripts/check-tokens-only.mjs` (skips without node).
- docs/PLAN.md: QA-025 row wording (summary and output, not "posts"; `tier1=ok` on the head commit; workflow PRs Tier 3).
- docs/decisions/ADR-0076-phase-1-module-scope.md: item 22 (Proposed) says the pass means `tier1=ok` on the head commit.

- Follow-up after an independent fail-open review: content denies widened (node modules, dynamic import, bare `fetch`/`process`/`eval`/`globalThis`, `document.cookie`, `new Image`, `<form>`/`<script>`/`<iframe>`, remote CSS `url()` and `@import`); removed lines that touch auth, session, role or redirect logic block; delimiter defang normalises Unicode and spacing; summary strips format characters and defangs links; job output `tier1_sha`. 93 tests.

## Decisions
- Stricter reading where the reviews differ: eligible but not ok (model skipped, failed or blocking) exits 1; not screen-only exits 0 with `tier1=no` (stays Tier 2).
- Default model `gemini-3.8-pro` follows agents/model-registry.md (API id UNVERIFIED).

## Tokens or cost
Unknown.

## Next step
Eldon creates the `qa025-review` Environment (required reviewer) with a dedicated spend-capped key `QA025_REVIEW_API_KEY`; then a live run on a screen PR before QA-025 is `done`. Open question: PRs that also edit docs/PLAN.md are never screen-only under this allow-list.
