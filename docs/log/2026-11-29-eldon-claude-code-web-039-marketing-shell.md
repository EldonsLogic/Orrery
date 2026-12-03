# Session log: web-039-marketing-shell

Date: 2026-11-29
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: WEB-039

## Summary
Ported the partner's site design (PR #416) into web/marketing as the site shell: tokens-only styles, self-hosted Cairo and Readex Pro, header with mega menu, footer, a placeholder for every page in the information architecture, and SEO plumbing (metadata, hreflang, sitemaps, noindex until launch, breadcrumb and Organization data).

## Files touched
- web/marketing/src/site/: page map, menu, footer, SEO helpers, SITE_PUBLIC flag
- web/marketing/src/components/site/: header, mega panel, footer, breadcrumbs, reveal, placeholder page
- web/marketing/src/app/: layout (fonts, shell, noindex), catch-all page route, robots.txt and sitemap routes
- web/marketing/src/styles/: site-base, site-header, site-pages CSS (tokens only)
- web/marketing/messages/{en,ar}.json: nav, footer, common and pages namespaces
- web/marketing/scripts/copy-logos.mjs, package.json, tsconfig.json (rewritten by Next), web/pnpm-lock.yaml
- web/vitest.config.ts: includes the marketing tests
- docs/PLAN.md: WEB-039 doing

## Decisions
- Eldon, 2026-11-29 (Q-734 on #416): port the partner's design into web/marketing instead of shipping Website/ as a second site.
- Delegated: a Sonnet worker built the shell; review and screenshot checks by Opus (Claude, same family as the author).

## Tokens or cost
Unknown or approximate, if known.

## Next step
WEB-039 slice 2 (module template with Sesh demo, three steps and sample output) and WEB-040 module pages from the drafted copy.
