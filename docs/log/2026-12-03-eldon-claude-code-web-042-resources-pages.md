# Session log: web-042-resources-pages

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-042, WEB-039

## Summary
Checked origin/main first: compare, guides, glossary, facts and trust routes were placeholders only, and WEB-042 was not covered by any merged PR. WEB-039's scope (site shell, mega menu, footer, message namespaces with parity test, SEO plumbing, noindex, breadcrumbs, Organization data, home page) is merged (#418 and later), so WEB-039 is flipped to done. Built the WEB-042 pages: compare hub plus 5 vendor and 2 method pages, guides hub plus 4 guides, glossary hub plus 14 terms, /facts and the trust centre, in English and Arabic. Marketing stays noindex. Company and legal pages are not drafted (they need counsel, LEG rows), so WEB-042 stays `doing`.

## Files touched
- web/marketing/content/resources/**: copy (en and ar) for compare, guides, glossary, facts, trust
- web/marketing/src/site/resources.ts, resource-slugs.ts; pages.ts (guide and glossary pages); catch-all route
- web/marketing/src/components/site/resource/*, src/styles/site-resource.css
- web/marketing/messages/{en,ar}.json: resKit namespace and page titles
- web/marketing/src/__tests__/resources.test.ts
- docs/PLAN.md: WEB-039 done, WEB-042 doing

## Decisions
- Vendor rows state only what the vendor's own page said on 2026-12-03 (read through a summarising fetch tool: re-check before launch) and say "not found" where silent. Seshna side says pre-launch, no price, e-invoicing planned and not live.
- Trust centre lists designed vs later controls from docs/security/security-baseline.md and claims no certification, residency or AI-provider handling.
- Arabic names of ZATCA, GOSI and others come from translating the English names; not read from official Arabic pages (UNVERIFIED).

## Tokens or cost
Not measured. One researcher subagent for vendor facts.

## Next step
Counsel review of compare pages (IA rule). Re-check vendor figures by eye. Company and legal pages after counsel (WEB-042 remainder). Glossary growth toward 40 terms and further guides (VAT returns, zakat, WPS, end of service) as sources are read.
