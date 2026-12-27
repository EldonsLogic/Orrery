# Session log: qa-014-browser-pass

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: QA-014

## Summary
Real-browser accessibility pass (WCAG 2.2 AA) over web/app, web/marketing and web/public in English and Arabic, light and dark: a repeatable runner in the Web check, fixes in the shared components (A-21 to A-34), screen-reader script for a person in the spec. No delegated tasks.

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

Review round 1 (RULES 42: changes needed, 1 High, 5 Medium, 7 Low): 11 app pages had counted as checked while showing "not found" or nothing; an empty, crashed or missing page now turns the pass red; demo pages come from a second build; contents links, date fields, tablet rail fixed; 404 page per language built. Left: prove the host's status 404 on a preview.

Review round 2 (RULES 42 failed on the 404 `routes`): `routes` removed, so the policy header stays; `404.html` links to the Arabic page. Error, loading, signed-out and redirect screens no longer count as a page; 5 demo pages are listed as not checked (no demo server); the summary counts only pages with their content.

## 2026-12-27: Eldon's answers written down, `main` joined
Tool and model: claude-code / claude-opus-5-6.
- **Answers:** the page "not found" in each language and the animation that plays once: Eldon said yes on 2026-12-26; the partner has not answered.
- **Joined by hand:** `ConsoleShell.tsx` (the skip link stands above the strip of `main`), `SideNav.tsx` (the names on the short rail and the menu of the online demo), `BrandingScreen.module.css` (the full text colour of `main`, which has more contrast than the mix used here) and `web/eslint.config.mjs` (both sides' folders).
