# Session log: arabic-transcreation-home

Date: 2026-12-02
Author: eldon
Tool and model: claude-code (Opus orchestrating, Sonnet writing)
Plan IDs: BRD-016

## Summary
Rewrote 101 Arabic strings on the home page, the shared messages and the platform, how-it-works and Sesh pages. Each was written for an Arabic reader from the meaning of the English rather than translated, following docs/brand/13-arabic-style.md.

## Files touched
- web/marketing/content/home/ar.json: 56 strings (hero, problem, shift, setup, groups, trust, FAQ, module and screen descriptions)
- web/marketing/messages/ar.json: 10 strings
- web/marketing/content/pages/{platform,how-it-works,sesh}.json: "ar" blocks only, 35 strings

## Decisions
- "Code computes" stays "الكود" (masculine agreement) everywhere; added to the glossary in docs/brand/13-arabic-style.md.
- The five home chapter headlines from #433 are kept.

## Checks
- JSON valid; en/ar key parity identical; no engine names; Seshna and Sesh in Latin letters.
- web/marketing vitest: 40 passed. check_repo_hygiene OK.

## Next step
A native copywriter reads the flagged strings (listed in the PR). BRD-016 continues with the module and solution pages (separate PRs), then the headline-first storytelling pass (WEB-039).
