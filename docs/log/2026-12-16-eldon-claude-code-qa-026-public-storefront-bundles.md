# Session log: qa-026-public-storefront-bundles

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-026

## Summary
The bundle engine and GPL check (ADR-0074 rule 2) now covers the public pages and the storefront as well as the two static exports. QA-026 stays doing: `web` is not a required check on main.

## Files touched
- web/scripts/check-bundle-engine-gpl.mjs: app/out, marketing/out, public and storefront are each required; source-shipped trees skip test files and node_modules; declared npm dependencies there fail (nothing scans them)
- web/scripts/check-bundle-engine-gpl.test.mjs: planted violations in public and storefront, missing bundle, real trees clean
- .github/workflows/web.yml: copy the public tokens into static/ before the check, as the host build does

## Decisions
- None. Storefront has no deploy or build yet, so its source tree is scanned; if it gains a build output, the scanned dir moves with it.
- services/studio/static is left out: a loopback-only local tool that is never deployed.

## Tokens or cost
Unknown.

## Next step
QA-026: Eldon adds status check `web` to the required checks of ruleset 28949692 on main, then the row flips to done.
