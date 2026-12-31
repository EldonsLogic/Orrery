# Session log: erp-008-deny-63

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: ERP-008

## Summary
ERP-008, DENY-63 (ADR-0039 items 23 and 24): a person whose role hides a field can no longer filter, sort, group, count or sum by it through the one list route a caller can reach, and a hidden name gets the same bare 404 as an unknown one. Measured first on a throwaway bench (synthetic data, engine 15.131.0): the engine's own checks miss five ways, each of which answered with rows, an order or groups that depend on the hidden value:
- a sort or group-by name in another case (`CUSTOM_CREDIT_LIMIT desc`), on the type or on a child table;
- a filter named `ifnull(<field>, '.name.')` (filters, or-filters, the four-part and the dict form);
- a bare sort name that is no field of the listed type but of a joined link type (a sales order list sorted by its customer's hidden value);
- a child table hidden through its table field while the child field stays on level 0 (read, filtered and sorted);
- a tree filter (`descendants of`) whose value is a filter dict: the engine looks it up on the linked tree type with no level check, so a customer list was filtered by a territory's hidden field.

The engine also told a hidden name (403 with the name) from an unknown one (417 or 500), answered `sum(hidden)` with 200, and let an alias spelled like a meta column (`_COMMENTS`) group by that column.

The fix is one engine hook, run inside the engine's own sign-in step after a key or token has set the user: on `GET /api/resource/<type>` for the route guard's read types, every name in `fields`, `filters`, `or_filters`, `order_by` and `group_by` must be a column this user may read, spelled exactly (or one of the meta columns `_user_tags`, `_assign`, `_liked_by`, `_seen`). Filter values must be plain values, and a tree operator's value one record name. Anything else, including expressions and odd shapes, is refused. A user who may read every name sent keeps the engine's own answer, except that expressions and functions in a sort are now refused for everyone.

Tests (synthetic data):
- Offline: `test_erp_008_hidden_field_guard.py` 10 tests passed. 22 code changes, each taking out or weakening one check in the guard file (made in the worktree and undone after), each turn a test red.
- Bench: `test_erp_008_hidden_field_real_bench.py` 10 of 10. With the hook taken out (in the scratch copy only), 40 sub-cases of tests 02 to 06, 09 and 10 fail; tests 07 (closed routes) and 08 (single record) pass either way, as expected.
- Neighbours, offline: route guard and WSGI guard with the new file 73; act-as hook, document and render worker 109 (2 skipped); default deny and role scopes 71; the other files that read `hooks.py` 242 passed, 15 skipped (bench only).
- Bench, fresh site, the runner's whole CE-SEC-005 module list in its own order (this file included): 208 tests, 10 skipped (as in CI), one failure: the render worker's import-every-module test imported throwaway probe scripts in the bench copy (not in the repo); with them removed that file passed 33 of 33. An earlier failure of the live HTTP test_11, seen on the probe site in another order, did not come back.

## Files touched
- `apps/engine/change_engine/change_engine/api/list_field_guard.py`: new; the list route guard.
- `apps/engine/change_engine/change_engine/hooks.py`: `auth_hooks` entry.
- `apps/engine/change_engine/change_engine/tests/test_erp_008_hidden_field_guard.py`: new, offline.
- `apps/engine/change_engine/change_engine/tests/test_erp_008_hidden_field_real_bench.py`: new, real bench.
- `.github/workflows/tests.yml`: the offline file in the ERP-020 request guard step, the bench file in the bench comment list.
- `infra/dev/docker/run_real_bench_ci.py`: the bench file in the CE-SEC-005 bench run list.
- `docs/architecture/role-and-permission-mapping.md`: DENY-63 state; DENY-22 and DENY-64 (routes closed to callers, not passed); open point 2.

## Decisions
- None new. Security change (RULES 42): needs the security review by a different model before merge.

## Tokens or cost
Unknown.

## Next step
ERP-008: the fingerprint and hourly check (ADR-0039 items 9, 17, D-1); DENY-22 and DENY-64 on a bench before export is given on any masked or scoped grant; print and PDF routes for DENY-66.

## It stands on #1212 (written by the coordinator, Claude Opus 5.6)
The branch starts at #1212 at `5c171f17`; that head carries #1207, #1206 at `767fa66c` and #1198 at `69a1d1a9`.

Cross-lane: approved by eldon (Eldon's side, on Eldon's general word of 2026-12-30, not read by him, #950 comment 8244486079: #1207 and the branches on it carry #1198 and #1206 unchanged; no edit of ours in that lane)

- Proof: `python3 scripts/check_lanes.py --base 767fa66cd0b8ee4fa9ee8e621dca65266aecceb5 --actor sayegh9` says "Lane check OK (partner: no edits in the other founder's lane)."
