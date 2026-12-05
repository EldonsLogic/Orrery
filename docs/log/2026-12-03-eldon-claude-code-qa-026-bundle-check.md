# Session log: qa-026-bundle-check

Date: 2026-12-03
Author: eldon
Tool and model: claude-code
Plan IDs: QA-026

## Summary
QA-026: CI check that shipped web bundles (and mobile or desktop bundles once they exist) contain no engine package or file name and no GPL or AGPL licence, with a planted-violation test.

## Files touched
- web/scripts/check-bundle-engine-gpl.mjs and .test.mjs: the check and its tests (planted violation fails, clean passes, missing bundle dir fails closed)
- .github/workflows/web.yml: runs the check after the build
- web/package.json: check:bundles script
- docs/PLAN.md: QA-026 set to doing

## Decisions
- None. Implements ADR-0074 rule 2. LGPL is not matched on purpose (needs its own review).

## Tokens or cost
Unknown.

## Next step
QA-026 stays doing until the PR merges and the Web workflow is a required check (branch protection is not visible from here; UNVERIFIED). Mobile and desktop bundle dirs (../mobile/dist, ../desktop/dist) are scanned automatically once they exist. No scripts/ files touched, so no overlap with QA-027 or QA-030.
