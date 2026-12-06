# Session log: web-043-marketing-tools

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: WEB-043,WEB-039

## Summary
Built the four marketing tools (VAT, end of service, zakat estimate, e-invoicing readiness) with all maths in tested code, plus the tools hub and the integrations directory, in English and Arabic; WEB-039 confirmed finished and marked done. Tier: tax-ledger-payroll for the calculators (public estimators, not ledger code). Marketing stays noindex.

## Files touched
- web/marketing/src/site/tools/: money, vat, eosb, zakat, readiness, rules (sources, confidence tags, dates), copy loader
- web/marketing/src/components/site/tools/: widgets, form fields, tool page, hub, integrations page
- web/marketing/content/tools/tools.json: all copy, en and ar blocks
- web/marketing/src/styles/site-tools.css, layout.tsx (css import), [...slug]/page.tsx (routes and metadata), pages.ts (four tool pages), messages en/ar (page titles)
- web/marketing/src/__tests__/tools-calc.test.ts, tools-content.test.ts
- docs/PLAN.md: WEB-039 done, WEB-043 doing

## Decisions
- Rules come from docs/research/marketing-country-facts.md (checked 2026-11-29); each rule on the page shows its source, a confidence label and the date. EXCERPT-tagged facts (Saudi VAT 15%, Saudi end of service, zakat 2.5%) are labelled "to re-check".
- Not modelled, on purpose: Egypt and Qatar VAT rates (unverified, user enters a rate), Saudi resignation scale (sources disagree), full zakat base list, Egypt and Qatar end of service. Pro-rata months for part years and the zakat base layout are labelled our assumption.
- No provider is named on the integrations page: no adapter is in a contract or plan row (IA rule). Families only, status In build or Planned, none live.
- Copy lives in content/tools/tools.json (the pattern of content/pages) to avoid message-file conflicts with WEB-042.
- Seshna stays in Latin letters in Arabic copy; ZATCA is written in Latin because its Arabic name is UNVERIFIED in the facts note.

## Tokens or cost
Unknown.

## Next step
Accountant sign-off of the four calculators' rules (not yet obtained). Native Arabic review of tools.json (including the Qatar tax authority and HRSD names). Re-check the EXCERPT facts against primary documents. WEB-044 (indexing at launch) is unchanged.
