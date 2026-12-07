# Session log: web-050-sam-review-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code
Plan IDs: WEB-050

## Summary
Fixed the partner's review of #504: WEB-050 back to `doing` (wiring open), tests that run the confirm action (refusal, rejection, en and ar), outcome as `{kind, code}`, arrow mirrored in RTL, icons on badges, no English signer names in the fake, PP-012 sentence covers a non-signer, reload cleanup after onDone, wiring notes in port.ts. Vitest 403 pass; tokens, RTL, css-vars, tsc, eslint clean.

## Files touched
- web/app/src/packpublish/ (model, port, tests), web/app/src/components/packpublish/, web/app/messages/en.json and ar.json (PP-012 sentence)
- docs/PLAN.md: WEB-050 row

## Decisions
- None. Pack view permission and wiring ADR left to Eldon.

## Tokens or cost
Not recorded.

## Next step
Partner re-review; Eldon: pack permission, wiring ADR, native Arabic review.

## Update: permission decision (Eldon, 2026-12-04)
Decision by Eldon in chat: add a `packs.view` permission instead of reusing `factory.view` (Q-470); it is added with the wiring ADR and security review, and `factory.view` stays until then. No code change now: `can(roles, 'factory.view')` in PackPublishScreen.tsx and ConsoleShell.tsx are the two seams to switch. docs/open-questions.md is not in this PR's paths, so Q-470 is updated by the wiring ADR PR.
