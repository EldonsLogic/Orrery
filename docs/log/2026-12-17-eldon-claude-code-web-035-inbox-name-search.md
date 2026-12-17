# Session log: web-035-inbox-name-search

Date: 2026-12-17
Author: eldon
Tool and model: claude-code (Sonnet)
Plan IDs: WEB-035

## Summary
WEB-035 slice: a name search on the inbox list (fixtures only, screen only under ADR-0076 item 22: Tier 1). Names only, never message text; folds case and Arabic marks and letter variants. Instagram stays out (Q-724).

## Files touched
- web/app/src/components/inbox/{fixture.ts,InboxViews.tsx,inbox.test.tsx}: nameMatches, search field, tests
- web/app/messages/{en,ar}.json: inbox.filter.search
- Review fixes (Opus, PR 809): nameMatches moved into InboxViews.tsx (inside the QA-025 screen allow-list, so Tier 1 holds); tests for names-only search and each Arabic fold, each shown to fail under a temporary mutation; teh marbuta, Farsi yeh and kaf folded; spaces collapsed; toLowerCase; autoComplete off.

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown.

## Next step
WEB-035: Instagram thread after Q-724 closes and DSC-024 enables it; row stays doing.
