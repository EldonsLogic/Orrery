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

## Fix round after the review (claude-sonnet-5-6; review by claude-opus-5-6)
- Fixed H1, H2, M1 to M5 and Lows L1 to L7; L8 left (a data question, the Blueprint says what the screen says).
- `approve_large` is now "Approve large order" / «اعتماد الطلب الكبير» in both web fixtures; no Department row for the owner; the own-role preview states ADR-0060 item 6.
- Rights: a step or action never shows as done alone where a rule asks for another person; what the reader cannot place shows as "May need an approval". Tests run the sample and the trading template for every role.
- Open: the record screens still gate the tax invoice submit with "Needs approval" (`RecordForm.tsx`) and offer Export to roles without the right.

## Partner review fix round (claude-sonnet-5-6)
- Closed H1, H2, M1, L1 to L3, L5 and L6; L7 is a note at the port. With no tool facts a step or action shows as "May need an approval"; a posting other than the sales invoice too, as no policy row for it is read here.
- L4, the one rule: on a record with a workflow the screen lists the steps that name the role, and not the words submit, cancel or approve. In the sample that leaves out General manager `approve` on sales orders (no step names the role) and the word `submit` of Warehouse keeper (their listed step is "Confirm delivery").
- Open for the founders: R3 shown as "Needs approval" on the record screens; sole owner self-approval (Q-41) against `selfApproval: false`.
