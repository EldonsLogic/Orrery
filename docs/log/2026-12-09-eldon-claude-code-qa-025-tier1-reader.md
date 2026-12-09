# Session log: qa-025-tier1-reader

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: QA-025

## Summary
Built the QA-025 reader: `scripts/read_tier1.py` reads `tier1` and `tier1_sha` for a PR head and voids the result when the PR touches `.github`; the screen workflow now publishes its result as one notice annotation so it can be read over the API. QA-025 stays `doing` until a live run on an eligible screen PR is logged.

## Files touched
- scripts/read_tier1.py: the reader (read-only `gh api` GETs; fails closed to `tier1=no`)
- scripts/tests/test_read_tier1.py: 40 tests, written first (every gap reads `tier1=no`)
- .github/workflows/screen-pr-review.yml: `if: always()` step that writes one `QA-025 result` notice annotation (`tier1`, `tier1_sha`, PR number, base ref), values whitelisted in shell; no new permission, action or secret
- docs/log/2026-12-09-eldon-claude-code-qa-025-tier1-reader.md: this log

## Decisions
- Result channel is a check-run annotation: job outputs and the step summary are not served by the REST API (checked on run 48401790735: check-run output summary null, no annotations). Rejected: upload-artifact (adds an action pin), log grep (finding text is in the log).
- The reader voids the result when the PR base is not the default branch or the annotation's base or PR number differ: a stacked or retargeted PR ran workflow and script code that is not on main, and the run object's `pull_requests` shows current PR data, not the data at trigger time.
- The newest first-pass run on the head decides, never the newest green one.

## Tokens or cost
Unknown.

## Next step
QA-025 (owed before `done`): merge this PR (Tier 3, line-by-line by Eldon, partner review); then open or wait for an eligible screen PR on main inside the allow-list (`web/app/src/ui`, `src/styles`, `messages`, or a module screen folder), run `python3 scripts/read_tier1.py --pr <n>` and log the live run; the PLAN flip goes in a separate docs PR. Live check today: `read_tier1.py --pr 640` printed `tier1=no` (base not main, no annotation), as expected.
