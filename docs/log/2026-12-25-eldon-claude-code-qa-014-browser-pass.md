# Session log: qa-014-browser-pass

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: QA-014

## Summary
Real-browser accessibility pass (WCAG 2.2 AA) over web/app, web/marketing and web/public in English and Arabic, light and dark: a repeatable runner in the Web check, fixes in the shared components (A-21 to A-31), screen-reader script for a person in the spec. No delegated tasks.

## Files touched
- web/scripts/a11y-browser/: the runner, its control page, confirm-dialog flow, open list
- web/app/src, web/marketing/src: the fixes and two DOM test files
- docs/specs/qa-014-accessibility-audit.md, docs/PLAN.md, .github/workflows/web.yml

## Decisions
- No new library: the runner speaks the DevTools protocol to an installed Chrome.
- At 400 % zoom (screen under 30rem high) the app's top bar is not sticky.

## Tokens or cost
Unknown.

## Next step
QA-014: the person's passes and the three open points in the spec.
