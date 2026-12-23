# Session log: qa-014-console-axe

Date: 2026-12-23
Author: eldon
Tool and model: claude-code, Claude Sonnet 5.6
Plan IDs: QA-014

## Summary
The axe run now covers the console screens (21 cases, Arabic and English); axe reported no violations, so no component changed.

## Files touched
- web/app/src/ui/axe.test.tsx: console cases inside the staff shell (normal, empty, pending, failed, refused, errors, denied, grant banner).
- docs/specs/qa-014-accessibility-audit.md: coverage and status lines.

## Checks
- Sabotage run: removing the console language select's label, and emptying the tenant search label, each made the console cases fail; both restored.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
QA-014: open the PR for this branch when the open-PR cap allows. Still not covered: contrast and geometry, screen readers, real browser, and the component request and pack publishing pages linked from the console.
