# Seshna interactive product website

Standalone, local-only Seshna marketing website. A hero carousel of five cards (the original hero with its Nuqta S field; the mark drawn in dots; setting up, with an Ask Seshna line that types sample requests; the day; people approve) leads into two a2ui-style showcases built from real product captures: setting up the business and running the day. In each, choosing a request on the left types it into the composer, and the real screen assembles region by region on the right. The other sections stream their text in once on first view and carry concept visuals (today's tools turning into one workspace, a sample view for every module, a draft-to-audit pipeline). No assistant panel or chat drawer is present.

## Run locally

Requires Node.js 22.12 or later and npm. Run `./start-local.sh` to install missing dependencies, build, and serve. Or:

```bash
npm ci
npm run dev
```

Open http://127.0.0.1:5180. Both development and production preview bind only to loopback, with a strict port. For production:

```bash
npm run build
npm run preview
```

Stop with Ctrl+C. Stop an existing instance before starting another.

## Verify

```bash
npm run typecheck
npm test
npx playwright install chromium --only-shell
npm run test:e2e -- --workers=3
npm run build
```

Browser checks cover desktop/mobile, all eight screen stories (setup and daily), typing then building, replay, text streaming, the problem visual, clickable module views, phone story chips, the trust pipeline, English/Arabic, themes, reduced motion, canvas pause, and local assets. The e2e run writes screenshots to design/a2ui-*.png (git-ignored).

## Architecture and boundaries

- No live model and no A2UI renderer: the showcases are scripted stories over real captures (`src/ScreenShowcase.tsx`, scenes in `src/screens.ts`). There is no remote JSON input, upload, free-text command parser, or ERP backend.
- Setup stories: talk, Blueprint, how work flows, close the gaps. Daily stories: month overview, ask a question, approvals, change a record.
- The earlier A2UI SDK showcase (`Showcase.tsx`, `SurfaceBoundary.tsx`, `Dialog.tsx`, `src/a2ui/`) was removed. The unused `@a2ui` packages were removed; `npm audit --omit=dev` reports no vulnerabilities.
- Zustand holds presentation preferences only. All state is in memory. No analytics, cookies, storage, credentials, external runtime requests, or actual business actions.
- The canvas uses the supplied small Nuqta S path, uniform scaling, eased proximity displacement, and bounded density. It pauses offscreen/in background tabs, supports manual pause, disables pointer reactions on coarse input, and stays static for reduced motion.
- Product claims are grounded in the supplied content reference and product instructions. Roadmap status is not labelled on the site (founder decision); some module descriptions stay hedged. These are illustrative product experiences, not proof of current compliance/availability. Arabic copy needs native editorial review before publication.

## Identity and sources

Supplied Seshna SVG artwork remains unchanged, with light/dark and small-size variants. Alexandria and Readex Pro are bundled locally. The mark is adopted per the current product instructions; stale exploration wording in the supplied kit does not change that status.

Interaction references: https://a2ui.org/ and its client-integration documentation; hero-motion references: https://deepmind.google/ and https://gemma.ai/; content inspiration: https://ilora.app/. Reference layouts were adapted using Seshna assets and content, without importing their source, logos, customer claims, or certifications. See THIRD_PARTY_NOTICES.md.

This folder lives in the product repository under `Website/` (WEB-030, ADR-0083). It is standalone: its own package.json, no shared code with `web/`, and nothing is deployed from here yet. The source brand kit is not edited.

## Real product screens (setup and daily showcases)

`public/screens/*.jpg` are captures of the real Seshna app (`web/app` on the open WEB-029 design branches, PRs #366/#367/#373/#376/#377, built-in synthetic fixture data), 1440x900 at 1.5x, in English/Arabic and light/dark: `home/answer/approval/change-*` for the daily section and `setup-{talk,blueprint,flows,approve}-*` for the setup section. Engine names: none in the captured app's UI sources, message files or public assets (grep), and none seen in the captures. The stories are scripted, not a live model. Regions are percentages of the left-to-right capture; Arabic mirrors them. Daily regions are hand-set in `src/screens.ts`; setup regions are measured from the live DOM into `src/data/setup-regions.json`.

Captured from `origin/web-029-onboarding-design` at commit 78e48786 (it contains the other four design branches), with lucide-react 1.80.0 from this folder where the branch pins 1.75.0. Scripts: `tools/capture-screens.mjs` (daily) and `tools/capture-setup-screens.mjs` (setup, also writes the regions JSON); both expect the app on 127.0.0.1:3124. Re-capture when those PRs change: export the branch's `web` and `docs/brand` with `git archive` to a scratch folder, run `next dev --webpack`, set `platform.locale.v1` and `platform.theme.v1.tenant-fixture-synthetic.user-fixture-synthetic` in localStorage, then run the scripts. The setup captures show sample prices from the fixture (for example 2,242.50 SAR per month). Phone-size captures are not made yet.

## Generated feel and concept visuals

- `src/Generated.tsx`: every section heading and body streams in word by word once on first view, under a "Seshna · composing / ready" tag. Text always stays in the DOM; reduced motion shows it at once. Never nest two `useGenerate` blocks.
- `src/HeroCarousel.tsx`, `src/HeroField.tsx` and `src/DotArt.tsx`: the hero carousel of five cards: the original hero with its interactive Nuqta S field, the mark drawn in dots, setting up, the day, and people approving. Cards peek at both sides, loop and follow reading direction (in Arabic the next card is on the left); arrows, swipe and arrow keys move it, and inactive cards are inert. It moves on every 7 seconds, shown by a progress bar; hover, keyboard focus, "Pause motion", an offscreen hero and reduced motion hold it. Only the active card's drawing animates.
- `src/Visuals.tsx`: `HeroAsk` (hero cards), `ConvergeVisual` (problem: four tools a business patches together today, what each costs, and the one thing each becomes in Seshna), `TrustPipeline` (AI drafts, code calculates, a person approves, recorded; sample numbers only). Loops stop with "Pause motion", offscreen, and under reduced motion.
- Platform: every module in the three tabs is a button. Choosing one makes Seshna compose a sample view of it (`src/ModuleVisual.tsx`, data in `src/moduleVisuals.ts`): the request types in, then blocks (figures, tables, steps, levels, bars, chat, checklists, fields, a before/after change) appear one by one. On phones and tablets the view opens under the chosen module. Sample data: totals add up, VAT is 15% for Saudi and 5% for the UAE, the Hijri date is computed with `Intl`, and the e-invoicing views claim no certification. "Coming soon" labels are removed from the site by founder decision; `roadmap` stays in the data only.
- Modern touches: numbered monospace section tags (01–05) on every generated heading; a thin brand line sweeps under whatever Seshna is composing (story frames, module views, heading tags; off under reduced motion); the hero has a soft brand wash and a glow under Ask Seshna; the first module view composes only when it scrolls into view.
- Phones (640px and below): once a story screen is ready it zooms smoothly onto the highlighted area so it is readable; choosing or replaying a story shows the full screen again while it builds.
- Phones and tablets: the story choices in both showcases are compact chips (all four visible, no sideways scroll), with the chosen request spelled out under them and the screen right below.
