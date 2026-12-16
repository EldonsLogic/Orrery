# Session log: erp-044-legacy-adapter-read-test

Date: 2026-12-10
Author: partner
Tool and model: claude-code, Claude Sonnet 5.5
Plan IDs: ERP-044

## Summary
Added the ERP-044 acceptance tests: a site stored as `frappe` reads back as `change_engine` and the stored column stays `frappe`; a site stored as `change_engine` is unchanged. No production code changed. ERP-044 should not be marked done until a founder decides finding 1 below: when the store row is missing, a read leads to stored data being rewritten.

## Files touched
- `apps/engine/change_engine/change_engine/tests/test_bpl_012_engine_adapter.py` (lines 358-427, 71 lines added): a shared check at line 358 and two tests at lines 423 and 426. It reads `site_status`, `export_config`, `health`, `capabilities`, `plan`, `preview` and a repeated `provision_site` under both ids, before and after reopening the adapter on the same SQLite file, and compares the committed `engine_target_json` byte for byte after each one.
- This log.

## Tests
- `pytest apps/engine/change_engine/change_engine/tests/test_bpl_012_engine_adapter.py -q` with `PYTHONPATH=apps/engine/change_engine`: 15 passed, 32 subtests passed (13 passed before the change).
- Mutation check, patched in memory only: a read that saves the row fails the `frappe` test; removing `_canonical_site` fails the `frappe` test. The `change_engine` test passes under both, as expected.
- Simulated engine backend, one-off probe (not a committed test): after `site_status`, `export_config` and `health`, the operation-store column and the tenant-database copy both still said `frappe`.

## Findings (not fixed: `engine.py` is outside this task)
All line numbers are in `apps/engine/change_engine/change_engine/adapter/engine.py`. With an existing site row, no read rewrote it.

1. Rebuild of a missing store row. When the operation store has no row and the tenant-database copy says `frappe`, a read creates the row with `change_engine` (line 600: canonicalised, then saved). The read leaves the copy at `frappe`, but the next recovery sweep rewrites it to `change_engine` (line 944). Seen on the simulated backend. This conflicts with the ERP-044 row ("without silently rewriting stored data") and with ADR-0086 item 3 (reads only normalise in memory). `storage.py` cannot hold the fix, because the object is already canonicalised when `hydrate_site` receives it. A fix in `engine.py` would save the row first and canonicalise the returned object afterwards (not tried).
2. Replay of an outcome stored before the rename. A repeated idempotency key returns the stored outcome as it is (line 1002), so a pre-rename `provision_site` replay still reports `frappe` (reproduced by editing the stored outcome). Apply and rollback (line 1599) and `sync_members` (line 2030) return stored outcomes the same way (read from the code, not reproduced). A fix would canonicalise `engineTarget` in replayed outcomes.

Observation only, outside this row's read scope: later writes save the canonical id over a stored `frappe` (the `set_site_state` test hook, line 608, reproduced; apply and rollback finalize, line 1697, read from the code).

## Decisions
- Partner, ~10:52Z, verbatim: "A" on the coordinator's card for finding 1: fix the rewrite (rebuild of a missing store row from the backup copy, and the replayed old outcome) in `adapter/engine.py` after #674 merges, since #674 edits the same file; keep ERP-044 open (`doing`). This tests PR goes ahead now.

## Open items
- Findings 1 and 2: fix in `adapter/engine.py` after #674 merges (partner's "A" above), inside ERP-044; ERP-044 stays `doing` until then. No plan row added (RULES 53).
- `docs/PLAN.md`: ERP-044 set to `doing` by the coordinator in this PR (coordinator 130, Claude Opus 5.5, advisor Opus 5.5).
- Not run: tests against a real MariaDB or a real engine site; other engine test files (none of the helpers they import changed).

## Advisor calls
One, before finishing.

## Tokens or cost
Unknown.

## Next step
Coordinator commits, opens the PR (Tier 2) and gets a review from a different model (ERP-044).
