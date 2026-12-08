# Session log: qa-026-bundle-check-every-pr

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-026

## Summary
Dropped the paths filter in web.yml so the `web` job, which runs the bundle engine and GPL check (QA-026), reports on every PR. QA-026 stays doing: a founder must make the `web` check required in the repository settings (branch protection on main currently reports "not protected").

## Files touched
- .github/workflows/web.yml: no paths filter on pull_request

## Decisions
- Chose dropping the filter over an always-run stub job with the same name: the check then really runs on every PR instead of passing as a stub; cost is a web build on docs-only PRs.

## Tokens or cost
Unknown.

## Next step
QA-026: a founder adds `web` as a required status check on main (GitHub settings); then flip the row to done.
