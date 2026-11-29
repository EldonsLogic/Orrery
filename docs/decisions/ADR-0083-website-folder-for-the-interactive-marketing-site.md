# ADR-0083: Top-level Website/ folder for the interactive marketing site

Status: Proposed
Owner: partner
Approved by: pending (Eldon's review on the WEB-030 PR; this adds a top-level folder and edits the shared scripts/check_repo_hygiene.py)

Plan ID: WEB-030.

## Context
The partner built a standalone, interactive Seshna marketing site outside the repo: a Vite and React page with English and Arabic, light and dark themes, and real product captures. The captures come from the WEB-029 design branches and use synthetic fixture data. Work left on one machine is lost work (AGENTS.md), so the site must be in the repo.

`scripts/check_repo_hygiene.py` allows a fixed set of top-level entries. AGENTS.md says a new top-level folder needs an ADR. The founder asked for a folder named `Website`.

WEB-001 (Eldon, "Marketing website v1, bilingual", G2) and ADR-0022 place the production marketing site in `web/` as a Next.js app. This folder does not replace that plan.

## Decision
1. Add a top-level `Website/` folder that holds the interactive marketing site as a self-contained project.
   - It has its own `package.json`, lock file, tests and README.
   - It shares no code with `web/` and is not wired into the pnpm workspace.
2. Add `Website` to `TOP_LEVEL_OK` in `scripts/check_repo_hygiene.py`.
3. `Website/` is a shared path: it is not added to either lane in `scripts/lanes.json`. WEB-030 (partner) owns the current work.
4. Build output, dependencies, test results and screenshots stay out of git (`Website/.gitignore`).
5. Nothing is deployed from `Website/` until the founders decide how it relates to WEB-001 (Q-734).

## Alternatives rejected
- **`apps/website/`:** fits the existing layout with no CI change, but it is not the folder the founder asked for.
- **`web/marketing`:** Eldon's lane, and a different stack (Next.js per ADR-0022). Merging into it is WEB-001 work, not this import.
- **Keeping it outside the repo:** the work would be invisible to the other founder and could be lost.

## Consequences
- **Easier:** both founders can see, run and review the site (`cd Website && npm ci && npm run dev`).
- **Harder:** the repo now carries a second front-end stack. Until WEB-001 decides, two marketing-site paths exist.
- **Known gaps, recorded for WEB-001:**
  - The site defines its own colour and font tokens in `Website/src/styles.css`. They mirror the brand but are not imported from `docs/brand/tokens`.
  - It bundles Alexandria and Readex Pro, while ADR-0066 names Cairo and Readex Pro.
  - The product captures come from unmerged WEB-029 branches.
  - Arabic copy needs native editorial review.
- **Must be done:** WEB-001 decides whether to port this design into `web/` or adopt `Website/`. After that port, a later ADR may remove `Website/`.

## Supersedes
none
