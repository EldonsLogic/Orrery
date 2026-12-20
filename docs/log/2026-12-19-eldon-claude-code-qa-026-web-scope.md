# Session log: qa-026-web-scope

Date: 2026-12-19
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-026

## Summary
QA-026 is narrowed to the web bundles and marked done (Eldon's decision, 2026-12-19). ADR-0136 (Proposed, needs the partner's approval) records the change to ADR-0074 decision 3c. Two Low review findings on #879 are fixed.

## Files touched
- docs/PLAN.md: QA-026 narrowed, done
- docs/decisions/ADR-0136-qa-026-closes-on-web-bundles.md and INDEX.md
- web/scripts/check-bundle-engine-gpl.mjs and its test: unreadable package.json is a named violation; dist and out are skipped only next to a package.json

## Decisions
- ADR-0136.

## Tokens or cost
Unknown.

## Next step
Partner approves ADR-0136 on #879; Eldon merges.

## Round 1 review fixes (2026-12-20, claude-code, Sonnet 5.5)
- M1: the app search enters every `dist` and `out` folder; this replaces the Files touched line about skipping them.
- L1, L7: tests for the Capacitor, Cordova and NativeScript branches, each asserting the reason.
- L2 to L5: a manifest or dependency field that is not an object, and an unreadable folder, are named violations; messages say what is wrong and what to do.
- L6: added `@capacitor-community/*`, `electron-builder` and `forge.config.*`. Left out a bare `build.gradle` and `Package.swift`: neither is specific to an app.
- L8: the QA-026 row says the check covers a listed config file or framework dependency.
- M2 (partner approval of ADR-0136) stays open.
