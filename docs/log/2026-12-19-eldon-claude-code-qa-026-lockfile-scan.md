# Session log: qa-026-lockfile-scan

Date: 2026-12-19
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-026

## Summary
The bundle engine and GPL check (ADR-0074 rule 2) now also fails on an engine package name in web/pnpm-lock.yaml (minifying can drop it from the output), on a missing lockfile, and on a text file too large to scan. public and storefront were already scanned (#764). QA-026 stays doing: `web` is not a required check on main.

## Files touched
- web/scripts/check-bundle-engine-gpl.mjs
- web/scripts/check-bundle-engine-gpl.test.mjs: planted violations for the three cases

## Decisions
- None. Mobile and desktop bundles do not exist yet; their dist folders are scanned once they do.

## Tokens or cost
Unknown.

## Next step
Eldon adds status check `web` to the required checks of ruleset 28949692 ("protect main"), then the row flips to done.
