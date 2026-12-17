# Session log: web-homepage-option-b

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-045,WEB-042

## Summary
Marketing homepage Option B hero (EN and AR), scoped claims, real contact/demo page with mailto, internal preview note removed, mobile header with language switch and action, sample-data note kept visible on phones. Worked under WEB-045 (home, done) and WEB-042 (contact and company pages, doing); no row fits exactly, no row added.

Follow-up: homepage simplified to seven sections (static hero, setup, daily operations, capabilities grid, trust, FAQ, conversion); carousel, numbered journey and pain chapter deleted; homepage text cut about 42 percent (visible text of /en/ 10130 to 5883 characters, /ar/ 9019 to 5270).

Also: hero card restored to the old framing without the carousel (finished sample Ask exchange, plays once), footer headings stronger (token), Book a demo page with full form and one submission function (mailto today; real submission is pre-launch, owner Eldon).

Also: hero is a three-slide autoplay slider (pure rules in web/marketing/src/components/home/heroSlider.ts, tests in hero-slider.test.ts); pause/play is an icon-only button.

## Files touched
- web/marketing/content/home/{en,ar}.json: hero copy, nav label, scoped claims
- web/marketing/messages/{en,ar}.json: contactPage namespace, demoNote removed
- web/marketing/src/components/site/{ContactPage,PagePlaceholder,SiteHeader}.tsx, src/components/home/HeroCarousel.tsx, src/app pages, styles (home-hero, site-header)
- web/marketing/src/__tests__/home-option-b.test.ts (new), home.test.ts

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
Native Arabic read of the new Arabic copy before WEB-044 (RULES 32).
