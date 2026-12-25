# Session log: web-037-builder-lows

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: WEB-037

## Summary
The five Low findings of the APPROVED review of #1039, in one small PR (Tier 2, made-up data).

## Files touched
- web/app/src/components/email-builder/Builder.tsx: a change of audience, date or time withdraws a waiting approval; a move by drag is announced; a repeated announcement empties the live region first.
- web/app/messages/en.json, ar.json: a drag that ends nowhere says only "Nothing changed." (Escape and a drop outside look the same to the page).
- web/app/src/components/email-builder/builderLive.test.tsx: tests, each seen red first, except the test-send assertion, which covers existing behaviour.
- docs/open-questions.md: Q-977 (which row takes saving a template and real sending). docs/PLAN.md: the WEB-037 row names Q-977.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Review of this PR. Q-977 waits for Eldon; WEB-037 stays doing.
