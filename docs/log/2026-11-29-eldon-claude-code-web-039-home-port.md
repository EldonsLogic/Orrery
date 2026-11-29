# Session log: web-039-home-port

Date: 2026-11-29
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: WEB-039

## Summary
Ported the partner's current home page (origin/web-030-website at acdff143) into web/marketing, so one site carries his home and the internal pages; his product screenshots are rebuilt as live components with sample data.

## Files touched
- web/marketing/content/home/{en,ar}.json: his copy, unchanged except screen labels
- web/marketing/src/components/home/: 22 components (hero canvas carousel, typed requests, showcases, live screens, platform, trust, FAQ, closing)
- web/marketing/src/styles/home-*.css, src/site/home.ts, src/__tests__/home.test.ts
- web/marketing/src/app/[locale]/page.tsx and layout.tsx; old Home.tsx removed

- web/marketing/content/pages/*.json: module features and cross-module flows, rebalanced solution Blueprints and stories with alsoUses, country runHere sections, platform showcase
- web/marketing/src/components/site/page/ExtraSections.tsx, ContentIcon.tsx, src/site/content-icons.ts, src/styles/site-extra.css; content tests

## Decisions
- Eldon, 2026-11-29: bring the partner's home into web/marketing now and re-sync his later changes.
- Screens are recreations with sample data, so labels no longer say "real screen".
- Eldon, 2026-11-29: pages leaned on finance and tax; every page now shows the wider platform (CRM, inbox, campaigns, projects, HR, storefront, POS).
- Delegated: a Sonnet worker ported it; review by Opus (same family).

## Tokens or cost
Unknown or approximate, if known.

## Next step
Features and cross-module sections on module pages; rebalanced solution and country copy; re-sync the partner's home edits.
