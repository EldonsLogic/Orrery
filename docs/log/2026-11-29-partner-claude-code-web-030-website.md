# Session log: web-030-website

Date: 2026-11-29
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: WEB-030

## Summary
Imported the partner's interactive Seshna marketing site into a new top-level `Website/` folder. The site was built and iterated outside the repo with the partner over several sessions. It is not deployed.

## Files touched
- `Website/`: standalone Vite 8 / React 19 / TypeScript project with its own package.json, lock file, Vitest unit tests, Playwright e2e tests and README. Build output, dependencies, test results and screenshots are git-ignored. The unused `@a2ui` packages were removed; `npm audit --omit=dev` reports 0 vulnerabilities.
- `docs/decisions/ADR-0083-website-folder-for-the-interactive-marketing-site.md` and `docs/decisions/INDEX.md`: new ADR (Proposed).
- `scripts/check_repo_hygiene.py`: `Website` added to `TOP_LEVEL_OK`.
- `docs/PLAN.md`: new row WEB-030 (partner, G2, doing).
- `docs/open-questions.md`: Q-734 asks how `Website/` relates to WEB-001.

## What the site does
- **Two a2ui-style story sections** ("How it works", "In your day"). Choosing a request types it into Ask Seshna, then a real product screen assembles region by region and the answer is highlighted. The screens are 32 captures from the WEB-029 design branches (commit 78e48786) with synthetic fixture data. On phones the choices are compact chips and the ready screen zooms onto the highlight.
- **Other sections** stream their text in on first view and carry concept visuals:
  - Problem: four tools a business uses today, each with its cost and the outcome in Seshna.
  - Platform: a sample view composed for each of the 30 modules; a collapsible accordion on phones.
  - Trust: a draft-to-audit pipeline.
- **Themes and language:** English and Arabic (RTL). Light and dark follow the system setting until the visitor picks one; the dark logo is used everywhere in dark.
- **No customer-visible engine name:** a grep of the captured app's UI sources, messages and public assets finds none, and none was seen in the captures. Text stays in the DOM, so search engines and screen readers can read it.
- **Founder decision:** "Coming soon" labels are not shown on the site. The `roadmap` flag stays in the data, and hedged module descriptions are unchanged.

## Checks
- **Website/:**
  - `npm ci`, `tsc --noEmit`, `npm test` (5 passed) and `npm run build` all pass.
  - `npx playwright test --workers=3` against the dev server: 20 passed, 2 skipped (phone-only tests on the desktop project).
- **Repo:** `check_repo_hygiene.py` OK, `check_docs.py` 0 errors, `check_plan_independence.py` OK, `scan_secrets.py` 0 hits.

## Decisions
- ADR-0083 (Proposed): top-level `Website/`, a shared path. The founder chose this over `apps/website/` when told that a new top-level folder needs an ADR and a hygiene change.

## Not done or unverified
- **Native Arabic review:** not done.
- **Phone-size product captures:** not made.
- **Tokens and fonts:** the site defines its own tokens mirroring the brand (not imported from `docs/brand/tokens`) and bundles Alexandria rather than Cairo (ADR-0066). Both are recorded in ADR-0083 for WEB-001.
- **Captures:** they come from unmerged WEB-029 branches and must be retaken if those change (`Website/tools/`).
- **Visible sample figures:** the setup captures show fixture prices.

## Tokens or cost
Unknown.

## Next step
- Eldon reviews the WEB-030 PR and ADR-0083.
- Founders answer Q-734 (port into `web/` under WEB-001, or adopt `Website/`).
- Native Arabic copy review.
