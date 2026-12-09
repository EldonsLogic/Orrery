# Session log: qa-025-review-463e-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: QA-025

## Summary
Applied the independent review of #463 at head 8b079c47 (items 1 to 10, Recommended options): named screen-folder allow-list, wider deny words, external-URL rule, narrowed browser-state rule, sensitive-import rule, removed-line deny words, a corrected workflow trust comment, one ADR-0076 item 22 clause and the QA-025 PLAN row wording.

## Files touched
- scripts/screen_pr_review.py: allow-list names crm, projects, manufacturing, marketing and inbox under `web/app`; marketing site dropped; new `external-url` and `content-sensitive-import` rules; `location` rule narrowed; message bundles get the URL rule only; removed-line deny gains audit, grant, approv.
- scripts/tests/test_screen_pr_review.py: bypass, URL, location, import and removed-line tests (probes A and B end to end).
- .github/workflows/screen-pr-review.yml: comment says a changed copy can write any tier1 value.
- docs/decisions/ADR-0076-phase-1-module-scope.md: item 22 clause (folders named in the script, checks are heuristics, marketing site not eligible; ADR still Proposed).
- docs/PLAN.md: QA-025 row done-condition (reader of tier1 and tier1_sha, `.github/` check, live run logged).

## Decisions
- None new; follows the review's Recommended options.

## Verification
- `python -m pytest scripts/tests` passes (130 in test_screen_pr_review.py, 291 in all of scripts/tests); check_docs, check_repo_hygiene, check_plan_independence, scan_secrets and check_lanes are clean.
- Live Actions behaviour is UNVERIFIED.

## Tokens or cost
Unknown.

## Next step
QA-025: re-review #463 at the new head; build the reader of `tier1` and `tier1_sha`.
