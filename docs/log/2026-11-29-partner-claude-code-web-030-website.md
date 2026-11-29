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

## Update: hero carousel
- **What changed:** at the partner's request, the hero is now a carousel of five large cards, modelled on the slider on a reference site's model page (layout only; no artwork or copy reused). The cards are:
  1. The original hero with its interactive Nuqta S field.
  2. The mark drawn in dots, with the existing "AI belongs in the way your business runs" copy.
  3. How it works, with the Ask Seshna line in a dotted blueprint.
  4. In your day.
  5. Why Seshna.
- **Behaviour:**
  - Neighbouring cards peek in at both sides, and the carousel loops.
  - In Arabic the next card sits on the left; arrows, swipe and arrow keys follow it.
  - It moves on every 7 seconds, with a progress bar. Hover, keyboard focus, "Pause motion" (renamed from "Pause background"), an offscreen hero and reduced motion hold it.
  - Inactive cards are inert. Only the active card animates.
- **Not kept:** a glass-effect variant was shown to the partner and dropped at their request.
- **Files:** `Website/src/HeroCarousel.tsx` and `Website/src/DotArt.tsx` are new. Changed: `HeroField.tsx`, `App.tsx`, `content.ts` (carousel strings), `styles.css`, `Visuals.tsx` (comment), `tests/site.spec.ts` and `README.md`.
- **Checks:**
  - `tsc` and Vitest (5 passed) pass.
  - Playwright passes against the dev server (24 passed, 2 phone-only tests skipped on desktop). New tests cover looping, a single h1, inert cards, Arabic direction, touch swipe versus mouse drag, autoplay advance, and hold on hover and pause.
  - Screenshots were checked at 375, 820, 1024, 1280 and 1536 px in both languages and themes, with no horizontal overflow.
  - Autoplay was measured in a real browser: it advanced at about 7 s and 14 s.

## Update: tagline
- **Change:** at the partner's request, the site's closing tagline is now "Crafted by us. Commanded by you." (Arabic draft: "نصنعه نحن. وتقوده أنت."). It replaces "Understand it. Build it. Run it.", which is gone from the site. A unit test pins the new line.
- **Files:** `Website/src/content.ts`, `Website/src/Information.tsx`, `Website/src/content.test.ts`.
- **Not done:**
  - `docs/brand/01-foundation.md` still lists the old line as the DRAFT logo-kit tagline. It is in Eldon's lane and was left for him.
  - The Arabic line needs native review.
