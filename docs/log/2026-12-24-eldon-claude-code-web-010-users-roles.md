# Session log: web-010-users-roles

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / sonnet-5-6
Plan IDs: WEB-010

## Summary
Users, roles and scopes screen at `/settings/users/` on sample data, read only (WEB-010).

## Files touched
- web/app/src/app/(app)/settings/users/, components/settings/users/, settings/users/: page, screen, port, rights reader, tests (with axe)
- web/app/messages/en.json, ar.json: `settingsUsers` block
- docs/PLAN.md: WEB-010 `todo` to `doing` (coordinator instruction; the pre-push hook refuses a `todo` row)

## Decisions
- None. Same access rule as the other settings screens (a role with `isAdmin`). People and their roles are sample data behind a read-only port.
- An action with risk class R4 in the record screens' tool set is listed under "only with an approval" (action-policy-table section 4).

## Found, not changed
- The Blueprint fixture gives General manager `approve` on sales orders, but no transition or approval step names that role, so the screen does not list it.
- The record screens' fixtures (`records/fixture`) have no General manager role.
- The contract has no "invite or manage people" right (ADR-0007 item 12 speaks of one).
- Scope sits on the role in the contract, so a person's branch cannot differ from the role's.

## Tokens or cost
Unknown.

## Next step
WEB-010: live port and role changes once the gateway has them (ERP-008); menu entry in SideNav and demo page list by their owners.
