# Session log: qa-026-apps-absent

Date: 2026-12-19
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-026

## Summary
The bundle check now fails if a mobile or desktop app appears in the repo, so the surface with no bundle yet is asserted absent (ADR-0074 decision 3c). Web bundles, including public and storefront, are already enforced and `web` is a required check on main. QA-026 stays `doing`.

## Files touched
- web/scripts/check-bundle-engine-gpl.mjs: findApps (app configs and app framework dependencies)
- web/scripts/check-bundle-engine-gpl.test.mjs: planted apps fail, web packages and installed modules pass
- docs/PLAN.md: QA-026 evidence and what keeps it open

## Decisions
- Row not flipped: ADR-0074 decision 3c keeps a rule's row open while a surface it protects does not exist, and the row names mobile and desktop bundles. Closing it on web alone needs Eldon to re-scope the row or read 3c as met.

## Tokens or cost
Unknown.

## Next step
Eldon decides whether QA-026 stays open until a mobile or desktop bundle exists or is re-scoped to web and flipped to done. The ruleset lets repo admins bypass required checks.
