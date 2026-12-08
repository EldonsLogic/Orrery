# Session log: web-015-help-centre

Date: 2026-12-07
Author: eldon
Tool and model: claude-code (Sonnet-class implementer; review by a different model)
Plan IDs: WEB-015

## Summary
Added a bilingual help centre at `/en/help` and `/ar/help` on the marketing site: nine answers in three topics, a search that filters as you type (Arabic folded for short vowels and letter variants), and a contact card with hello@seshna.com. Linked from the footer Company column, where the IA lists it (no mega-menu entry).

## Acceptance
The row has no acceptance text; the bar used is `docs/product/website.md` ("Help centre | Self-service | Searchable bilingual articles, contact"). The IA lists the help centre as "(separate)"; this slice lives on the marketing site as a section, scoped by the coordinator brief, and can move to its own host later without changing the content file.

## Files touched
- web/marketing/content/resources/help.json: en and ar copy (new).
- web/marketing/src/site/help-search.ts and src/__tests__/help-search.test.ts: search normaliser and tests (new).
- web/marketing/src/components/site/resource/HelpView.tsx, HelpSearch.tsx: page and client filter (new).
- web/marketing/src/site/pages.ts, icons.ts, resources.ts, components/site/Icon.tsx, app/[locale]/[...slug]/page.tsx: route, icon, loader.
- web/marketing/messages/en.json, ar.json: pages.help and help.* strings.
- web/marketing/src/styles/site-resource.css: help styles (tokens only).
- web/marketing/src/__tests__/resources.test.ts: help.json covered by the shape and banned-word tests.
- docs/PLAN.md: WEB-015 status.

## Checks
- vitest 113 passed, tsc clean, `pnpm lint` (eslint, tokens-only, RTL CSS, CSS vars, contrast) ok, `next build` ok, engine bundle check 0 violations, repo hygiene ok. noindex still on (`SITE_PUBLIC` untouched).
- Screenshots reviewed: EN light desktop (default, search hit, no results), EN dark desktop (page and footer), AR dark desktop (default, Arabic search hit, link arrow mirrored), AR light mobile 375px (email in <bdi>), EN light mobile 375px (no horizontal scroll).
- CI: never started for this PR; repo-wide `startup_failure` ("workflow file issue") on other PRs at the same time, not caused by this branch.

## Review
- Opus read-only review. Fixed: help-search digit test added; copy "keeps your place" corrected; import answer no longer lists data types that may not exist yet; Arabic spelling (افتراضيًا, مثلًا) and "ضوابط الأمان" wording; email wrapped in <bdi> in Arabic answers. Rejected: "normaliser strips Arabic-Indic digits" (the range stops at U+065F; checked in node, now covered by a test). Kept: details collapse when search is cleared (acceptable).
- Row set `done` in this PR, as WEB-054 did in #585.

## Decisions
- None needing an ADR. Copy avoids prices, build-progress claims and any claim about AI data access; the AI answer restates the trust centre rules.

## Tokens or cost
Unknown.

## Next step
More articles as the product ships (billing, users and roles, imports) once those flows exist; move to a separate help host if the IA requires it.
