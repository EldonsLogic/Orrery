# Session log: web-011-role-navigation

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5.6 (writer W76 for the coordinator of Eldon's side)
Plan IDs: WEB-011

## Summary
Menu, start page and every address of the signed-in area now follow one table of pages by role, read from the company's applied plan. Part 1 of 2; the row stays `doing`.

## Files touched
- `web/app/src/access/`: `pages.ts` is the table (who opens a page, its menu entry, the server check behind it), `plan.ts` reads the plan and refuses one it cannot read in full, `sample.ts` is the sample company's plan.
- `web/app/src/components/shell/`: `PageGate` (closed address, failed read), `RoleStart` (start page without the company's figures), `SessionProvider` (`planPort`, the one place where the real session and plan enter), `SideNav`, `AppShell`, `HomeView`.
- `web/app/src/updates/LiveUpdates.tsx`: the sample notices follow the role.
- `web/app/src/lib/session.ts`: a fourth sample company, without a plan. `lib/navigation.ts` is gone; the table replaces it.
- `web/app/messages/{en,ar}.json`: `shell.access`, one menu word. The Arabic is unreviewed (ADR-0033).
- ADR-0159 (Proposed), `web/app/README.md`, `docs/PLAN.md` (row to `doing`).

## Decisions
- Asked and answered: before a company has an applied plan, who opens the interview, the plan and its approval? Eldon, by button: "Only the first owner (Recommended)" (comment 8263955427 on #950), a click and not a read. The partner's answer is open. Recorded in ADR-0159 with what the real sign-in has to bring.

## Findings
- A warehouse keeper was offered the purchasing page and a seller the sales page, which the server would refuse. Both are closed now.
- `/approval/` and `/onboarding/` opened for every role. They open for the owner now.
- Sample notices about people and the inbox showed for every role. Fixed.
- A role limited to one branch or warehouse opens no records until SEC-024 builds the limit. The page says so.
- No server route exists yet behind the sales pipeline, inbox, marketing, projects, manufacturing, payroll, the plan page and branding: the table says `null` for each. They show samples only.

## Tests
See the pull request. `pages.test.tsx` tries five roles, no role, an unknown role, no plan and the first owner on every page file. Not checked: a real session, a screen reader by hand, a second model's read.

## Tokens or cost
Unknown.

## Next step
WEB-011 part 2: the module screens and settings drop their own role lists and ask the table; then the row can close for sample people. The real session comes with WEB-010 and WEB-062.
