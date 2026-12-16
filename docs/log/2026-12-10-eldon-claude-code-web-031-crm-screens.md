# Session log: web-031-crm-screens

Date: 2026-12-10
Author: eldon
Tool and model: claude-code (Claude Sonnet)
Plan IDs: WEB-031

## Summary
Built the CRM screens on fixtures from the BPL-052 contract: pipeline, lead list, lead record and opportunity record, in Arabic and English. Read only. The row was marked `blocked`; it was started because the capability matrix (section 9) is signed by both founders and ADR-0076 is Accepted, and there are no engine writes, so the M1 condition does not apply.

## Files touched
- web/app/src/components/crm/: fixture, views, host component, CSS, tests (21)
- web/app/src/app/(app)/crm/: routes `/crm/`, `/crm/leads/`, `/crm/leads/[id]/`, `/crm/opportunities/[id]/`
- web/app/messages/{en,ar}.json: new `crm` namespace only
- docs/PLAN.md: WEB-031 status

## Checks
- `pnpm exec vitest run` 966 passed; `node --test "scripts/*.test.mjs"` 238 passed; `pnpm lint`, `pnpm typecheck`, `pnpm build` passed.
- Static export viewed in a browser: Arabic RTL and English, light and dark, desktop; Arabic pipeline also at 375 px (no sideways scroll); no console errors.

## Decisions
- None. Totals come precomputed in the fixture, so the screens do no money arithmetic.
- Review tier: Tier 2. The QA-025 first pass allows only `.tsx` and `.css` screen files plus a new log; this PR also has a `.ts` fixture and the plan row change.

## Not done
- No sidebar link and no per-route page title: `lib/navigation.ts` and `RouteTitle.tsx` are outside this task's allowed paths. Open `/crm/` by URL.
- Arabic copy has not had a native-speaker review (RULES 32).

## Delegation
- None (no subagents).

## Tokens or cost
Unknown.

## Next step
Review of the PR. A later change in the shell can add the CRM link and page title.

## Review fixes (PR #681, Claude Opus review for Eldon)
- Mobile is hidden for `sales_rep` on lead and opportunity records, through `records/access.ts` `hiddenFields`.
- Pipeline and stage totals are now computed from the rows passed in (BigInt hundredths, weighted rounds half up). This replaces the precomputed constants and the "no money arithmetic" note under Decisions.
- Denied and not-found states have an `h1`.
- Added the CRM sidebar link and page title (`SideNav.tsx`, `RouteTitle.tsx`; allowed by the coordinator's follow-up), so the first "Not done" item above is closed. In the local static preview `document.title` reads "Seshna" on `/crm/` and also on `/home/`; cause not investigated.
- Checks: vitest 977 passed; lint, typecheck, build passed; sidebar link viewed in Arabic.
