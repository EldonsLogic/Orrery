# Session log: erp-008-answers

Date: 2026-12-31
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: ERP-008

## Summary
ERP-008: Eldon's side's answers on #1207 and #1212 (#950 comment 8245445366, decided by the coordinator on Eldon's general word of 2026-12-30, not read by Eldon one by one), the Lows of the two security reviews of #1207 and #1212, and the six Lows of the first read of DENY-63, in one change on top of DENY-63.
- Lost accounts: when a `full` member sync switches off enabled shadow users the member store does not hold (an engine write whose store write was lost), the adapter writes one warning line `lost_shadow_users_switched_off` with the tenant id, the site and how many. No user, member, e-mail or role name. No line when there were none, for a `delta`, or for left-over users that were already switched off. The line is written right after the commit, before the cache clears, so a failed clear does not lose it; when the commit itself fails, it is written after the switch-off is committed. They stay out of `disabled` in the answer (already pinned).
- Cached rules: a role write or disable that fails after its commit now clears the cached rules of every touched type on its own; one failed clear skips none of the others, and the first error still reaches the caller (#1207 review Low 1; S4 had already done this for the clear after a disable).
- ADR-0191: a section with Eldon's side's yes and its three conditions as named open work (clean-up after company set-up; hourly check with a person told; standard rules compared at every engine update), the list kept in its own file (D-5), and three sentences corrected (outgoing mail bench, DENY-63, the UAE open point).
- DENY-63 Lows: every alias on the caller list route is now refused with the same bare 404 (no caller of ours outside tests sends one), so an alias no longer tells which column names exist; a test ties the guard's path rule to the route guard's; tests for the surviving mutants; the DENY-63 row says what the bench runs and what it does not.

Not done: the sentence for ADR-0039 item 7 (a paused member or one with no active role holds no role on the switched-off account). ADR-0039 is Accepted, so it is not edited here; the coordinator decides where the sentence goes. The behaviour is built and tested (S2).

Tests (synthetic data, offline):
- S2 (sync hardening), S4 (default deny), role scopes, every SEC-022 file, BPL-068, ERP-012 and the DENY-63 guard file: 342 passed, 3,267 subtests (the bench classes skip offline).
- Adapter conformance suite: 438 passed, 1 expected failure, with each harness.
- The CI engine adapter step's file list: 241 passed; the request guard step (route guard, WSGI guard, DENY-63 guard): 76 OK.
- Each new guard broken once (in the worktree, undone after): each turns a test red, except `via` on aggregates in the list guard, which cannot widen anything.
- The real-bench file was changed for the alias answer only; it was not run here.

## Files touched
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`: the log line; cached rules cleared type by type.
- `apps/engine/change_engine/change_engine/api/list_field_guard.py`: no alias accepted.
- `apps/engine/change_engine/change_engine/tests/test_erp_008_sync_hardening.py`, `test_erp_008_hidden_field_guard.py`, `test_erp_008_hidden_field_real_bench.py`: tests.
- `docs/decisions/ADR-0191-built-in-and-automatic-roles-hold-nothing-off-the-list.md`: Eldon's side's conditions.
- `docs/architecture/role-and-permission-mapping.md`: the DENY-63 row.

## Decisions
- None new. Security change (RULES 42): needs the security review by a different model before merge.

## Tokens or cost
Unknown.

## Next step
ERP-008: condition (a) needs a place to run after a company is set up (the adapter has none); the fingerprint and hourly check (condition (b)); DENY-63 with the adapter's own layout and a scoped role on a bench.

## It stands on DENY-63
The branch starts at DENY-63 at `b6a32499`, which stands on #1212 at `5c171f17`; that head carries #1207, #1206 at `767fa66c` and #1198 at `69a1d1a9`.

Cross-lane: approved by eldon (Eldon's side, on Eldon's general word of 2026-12-30, not read by him, #950 comment 8244486079: #1207 and the branches on it carry #1198 and #1206 unchanged; no edit of ours in that lane)

- Proof: `python3 scripts/check_lanes.py --base 767fa66cd0b8ee4fa9ee8e621dca65266aecceb5 --actor sayegh9` says "Lane check OK (partner: no edits in the other founder's lane)."
