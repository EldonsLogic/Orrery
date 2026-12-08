# Session log: fix-377-sam-lows

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: WEB-029

## Summary
Fixed the six Lows from Sam's #377 review: cover warning badge icon, Cancel clears a failed approval, Seshna in `<bdi>` via `t.rich` instead of invisible isolates, a space between step title and spoken status, colour picker in a grid so it tracks a wrapped hint, upcoming stage mark at 70% (3.51:1 light) with a contrast-guard pair. The inherited #373 items (chat touch target, shell drawer rule, band mix at line 66) are #373's files and are answered there.

## Files touched
- web/app/src/components/blueprint/{BlueprintView,Proposal}.tsx, web/app/messages/{en,ar}.json: badge icon, Cancel reset, brand `<bdi>`
- web/app/src/components/onboarding/OnboardingFlow.tsx: title and status spacing
- web/app/src/components/settings/branding/BrandingScreen.module.css: grid picker row
- web/app/src/components/marks/Marks.module.css, web/scripts/check-contrast.mjs: mark opacity and its 3:1 guard (band share read from foundation.css)
- tests: blueprint, onboarding, marks, branding, check-contrast

Viewed: /settings/branding at 375 px in Arabic RTL in the local dev server; the hint wraps to two lines and the picker top matches the input top (486 px), with the error row shown too. English not viewed. Assistive technology not run.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Sam re-review of #377 (WEB-029); #373's inherited items on its own branch.
