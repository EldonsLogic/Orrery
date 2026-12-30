# Session log: erp-008-s1-scope-planner

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author; sub-agent of the coordinator). Two advisor calls; one more in fix round 1.
Plan IDs: ERP-008

## Summary
Slice S1 of ERP-008: a pure scope planner for branch, warehouse and department roles (ADR-0039 item 4 and 14), with offline tests, and ADR-0039 recorded as Accepted with both founders' own words. Nothing live changes: the planner has no caller, and every entity a place-limited role grants stays withheld, as on main.

## Files touched
- `apps/engine/change_engine/change_engine/adapter/role_scopes.py` (new):
  - A reviewed table of the place links (Link fields to a branch, warehouse or department, and every Dynamic Link) on each of the 17 mapped business types and every child table under them, read from the pinned engine's doctype definitions.
  - `plan_role` and `plan_member` give, for each role and each entity it grants, no place limit (company, own records), class 1 with the User Permission rows to write (`applicable_for` the type, `hide_descendants` on), class 2 (`item`, read only), or class 3 with one reason code from a closed list. Unreadable, missing or odd input refuses the whole role or member, with a code from a closed list, for every scope: empty values, places on a company or own-records role, a place that is not applied, a place of another kind, an unknown scope kind, `assigned_records`, a protected entity, an entity neither reviewed nor applied, a type granted twice, a grant without read (fix round 2: every scope), and different scopes on one shared type (`scope_conflict`). An applied entity with no reviewed entry is withheld (class 3) for a place role, and the role's other grants stay.
  - The place guard, `item`'s shown list and the item 14 gates are closed module constants, never caller arguments. A type that the engine alone could serve for reading says `place_guard_missing`, also for a read-only grant.
- `apps/engine/change_engine/change_engine/tests/test_erp_008_role_scopes.py` (new): 23 tests. The table is pinned to the adapter's mapping (a new mapped entity without an entry fails), to the place fields the contract examples name, and to a literal list of every engine place field and its flag (fix round 2); a field a later engine adds is S3's, which compares the site's own metadata with the table. Each denied case has an allowed control; the class 1 path runs on a synthetic entry with the gates patched.
- `apps/engine/change_engine/change_engine/tests/test_erp_020_route_guard.py`: `validate_link` added to the routes that are blocked for everyone (DENY-39 names it).
- `docs/decisions/ADR-0039-role-and-permission-mapping.md`, `docs/architecture/role-and-permission-mapping.md`, `docs/decisions/INDEX.md`:
  - Status Accepted, with the partner's answer (#950 comment 8231591221) and Eldon's two answers by button (#1153 comments 8235209466, for the text at 26bc537e, and 8235236366) quoted; each of Eldon's says "It is a click, not a read of the code."
  - Stale facts corrected: the gateway authorizer and ADR-0153 are on main (PR #1011 merged 2026-12-30, also where Q-992 and Q-995 are cited), ADR-0087 is Accepted, main's gateway already refuses with `scope_conflict`, and D-1, D-3, D-5 and item 25 now have Eldon's answer.
  - The five other Lows of the approval review are open points in the detail doc, section 9, with two new denied cases (DENY-66 other read routes, DENY-67 a lookup of the limit that fails or is odd; a lost row stays under item 14). No rule changed.

## Decisions
- None made. `hide_descendants` is on for every row because the place rule takes the nearest location of the scope's kind (a child warehouse is not inside its group), as the gateway does; this reads the accepted text and is noted for the review.

## Tokens or cost
Unknown.

## Next step
ERP-008 S2: `sync_members` and grant hardening (the new test file is wired into the tests workflow).

## Fix round 1
Review of #1203 by Claude Sonnet 5.5 (RULES 42 PASS, 2 Medium, 5 Low), fixed by Claude Opus 5.5:
- M1: Eldon's two answers are on #1153, not #950; every place in ADR-0039, the detail doc and this log says so.
- M2: the planner refuses an entity id outside the id grammar (`sales order`, `customer `, `Customer`); an alias inside the grammar (`item_price` beside `price_list_item`) is caught by the exact type comparison. "No place limit" is no right to a type: whoever writes rules from a verdict runs `_grant_doctype` first (in the `plan_role` docstring).
- L1: DENY-67 says "denied", as item 7 and RM-002 do. L2: item 25 and the answered-since line say what Eldon was asked. L3: the tests and the PR text say which place fields are pinned offline. L4: the three Dynamic Link rows carry the engine's flag; odd `values` or a stray scope key on a company role refuse. L5: this step.

## Fix round 2
Review of #1203 for Eldon by Claude Sonnet 5.6 (6567356399, REQUEST CHANGES, 3 Medium, 6 Low) and Eldon's side's later answers (comment 8236842663 on #950), fixed by Claude Opus 5.5 (one advisor call):
- M1: a company or own-records scope is accepted only in the gateway's shape, and stricter: no `values` key at all (`[]`, `""`, `0`, `False`, `{}` and also `null` refuse); a stray scope key (`value`, `warehouse`, `warehouses`) refuses for every kind; a role or grant key the Blueprint schema does not allow (a second `scopes` list) refuses; a test pins both key sets to the schema, and the S2 member-sync suite and the Blueprint fixtures were run against it with no new refusal. Each shape is tested through `plan_role` and `plan_member`.
- M2: `sales order`, `SALES ORDER`, `sales  order`, `sales_order ` and `customer ` beside the real id each refuse, as a test (fixed by round 1's id check). M3: the five ADR lines and the detail doc header were already fixed in round 1.
- Lows: the four answers Eldon's side took on Eldon's general word of 2026-12-30 (comment 8235789904: department scope, place names, item 19, other fence reasons; goods receipts) and the branch-above answer (8236842663) are recorded as one-sided, with the partner's yes still open. DENY-67 now says only "Denied, no change", as item 7 does. A literal list pins every engine place field and flag; a script compared it with the pinned engine's type definitions (erpnext 733286eb), 17 of 17 entries equal. Every grant needs read, also on a company role. Applied ids such as `company` or `employee` stay the adapter's `_grant_doctype` question: the member sync slice (ERP-008 S2) must run it before it writes.
