# Session log: erp-044-canonical-on-read

Date: 2026-12-18
Author: partner
Tool and model: claude-code / Claude Sonnet 5.5
Plan IDs: ERP-044
Model: Claude Sonnet 5.5

## Summary
Fixed the two findings of the 2026-12-10 ERP-044 log in `adapter/engine.py` (partner's decision "A"): a read now saves a rebuilt store row as the tenant-database copy holds it and reports `change_engine` only in memory, and a replayed outcome stored before the rename reports `change_engine` on a copy without touching the stored bytes. No write path changed (ADR-0086 observation stays). ERP-044 acceptance holds on every read and replay path I could reach; the row is not marked done here (coordinator decides).

## Files touched
- `apps/engine/change_engine/change_engine/adapter/engine.py` (+19/-2): `_get_or_hydrate_site` now calls `hydrate_site` with the record as the copy holds it, then canonicalises the returned object; new `_canonical_outcome`; `_acquire` applies it to a replayed outcome.
- `apps/engine/change_engine/change_engine/tests/test_bpl_012_engine_adapter.py` (+144/-1): three new tests next to the existing ERP-044 ones and two imports.
- This log.

## Where the task text was checked against the code
- Finding 1 holds (the old order canonicalised before `hydrate_site`, so the saved row said `change_engine` while the copy said `frappe`, and `_repair_state_copy` then rewrote the copy). Fixed as the task says.
- Finding 2 is only partly right: a `sync_members` outcome is `{syncVersion, created, updated, disabled, unchanged}` and has no `engineTarget`, so there is nothing to canonicalise. The test pins that its replay is unchanged and holds no `frappe`. `provision_site` carries `engineTarget`; apply and rollback carry `site.engineTarget`.
- `_canonical_outcome` touches only those two places, not a recursive walk, so a stored artifact or step text can never be changed by it.
- `in_progress` pending outcomes are not changed and have no test, on purpose: the pending outcome is built from `site.status()` of the site `_dispatch` already read through `_get_or_hydrate_site` (canonical), so current code never writes a legacy id into a pending outcome. A pending outcome from before the rename can reach a caller only after its lease expires; recovery then turns it into a final outcome, and a replay of that is canonicalised now.
- Only one `hydrate_site` exists (`SQLiteAdapterStore`, `adapter/storage.py:297`: saves the record as given, returns it); `store_api.py` declares it. Lane check: `apps/engine/` is partner lane in `scripts/lanes.json`.
- Noted, not fixed (pre-existing, out of scope): a replayed pre-rename apply outcome now pairs `engineTarget: change_engine` with an `exportHash` that may have been computed over an export that said `frappe`.
- `adapter/storage.py` and `frappe_backend.py` were not touched.

## Tests
Commands run from the worktree, `PYTHONPATH=apps/engine/change_engine`, pytest 9.2.0 in a scratch venv with pydantic (system python has neither):
- `test_bpl_012_engine_adapter.py` alone: 18 passed, 47 subtests (was 15 tests; +3 new).
- `test_bpl_012_engine_adapter.py` + `test_erp_046_component_binding.py`: 293 passed, 47 subtests.
- `python3 -m pytest services/blueprint/tests/adapter -q` (read-only): 385 passed.
- New tests: `test_rebuilding_a_missing_row_from_a_frappe_copy_saves_frappe_and_reports_change_engine` (simulated engine backend: copy set to `frappe`, store row deleted; `site_status`, `export_config`, `health` and two `recover_interrupted` sweeps; row and copy stay `frappe`, answers say `change_engine`), `test_rebuilding_a_missing_row_from_a_change_engine_copy_is_unchanged`, `test_replaying_an_outcome_stored_before_the_rename_reports_change_engine_and_keeps_the_bytes` (provision_site, two applies, a rollback and a sync_members; stored text rewritten to `frappe`; replay says `change_engine`, every outcome row byte for byte unchanged).

## Mutation checks (engine.py patched in place, restored byte-identical after each, `cmp` verified)
- Old order (canonicalise, then `hydrate_site`): 5 sub-test failures, all in the `frappe` rebuild test (3 reads, 2 sweeps); the `change_engine` copy test passes, as expected.
- Replay not canonicalised: 4 sub-test failures (provision_site, both applies, the rollback).
- Top-level `engineTarget` skipped: 1 failure (provision_site). `site.engineTarget` skipped: 3 failures (two applies, rollback).
- Replay that rewrites the stored outcome (write-back): 5 failures (the byte comparison).
- Run against main's real `engine.py` (`git show origin/main:...` swapped in, restored with `cmp`): 9 sub-test failures, 18 passed. Two of the three new tests fail on main (the `frappe` rebuild test: 3 reads and 2 sweeps; the replay test: provision_site, two applies, rollback). The `change_engine` rebuild test passes on main on purpose: it is the control case, like the existing `change_engine` read test.

## Checks
`python3 scripts/check_docs.py`: 0 errors, 1 warning (pre-existing broken link in `docs/log/2026-12-07-eldon-claude-code-fix-601-round2.md`, not mine). `scan_secrets.py`: 0 hits. `check_repo_hygiene.py`: OK (4452 files).

## Decisions
- None new. Applies partner's decision "A" in `docs/log/2026-12-10-partner-claude-code-erp-044-legacy-adapter-read-test.md`.

## Open items
- ERP-044 row status and the remaining ADR-0086 follow-ups are the coordinator's to set; I did not touch `docs/PLAN.md`.
- Not checked: a real MariaDB or real engine site; the `in_progress` pending outcome of an apply that began before the rename; other engine test files (only the two listed plus the blueprint adapter suite were run, per the brief).

## Advisor calls
One, before finishing (total: 1). It asked for: running the tests against main's real file, a lane check, the written reasoning for leaving `in_progress` alone, a check of every `hydrate_site`, and exact wording that the control test does not fail on main. All done above.

## Tokens or cost
Unknown.

## Next step
Coordinator reviews (Tier 2, different model than Sonnet 5.5) and merges; then sets ERP-044.

## Fix round 1 (review by Claude Fable 5.2 on head 066aa807)
Builder Claude Sonnet 5.5, advisor Opus 5.5. The text above stays as written; this section corrects it.
- Correction (L3): the "Files touched" counts above were off by one line on each file. At head 066aa807 the diff against main was `engine.py` +18/-1 and the tests +143/-1. After this round the diff against main is `engine.py` +20/-3 and the tests +246/-1 (this log is new).
- Correction (M1): the line "a pre-rename pending outcome can reach a caller only after its lease expires" is wrong. A worker that began before the rename (a rolling deploy) can still hold the key with a live lease; a second caller with the same key then gets `in_progress` with the stored pending outcome. That path returned the stored outcome without `_canonical_outcome`, so it could say `frappe`.
- M1 fixed in `adapter/engine.py:991` (`_acquire`, the `in_progress` return): `self._canonical_outcome(copy.deepcopy(info["outcome"]))`. Test `test_a_pending_outcome_with_a_live_lease_reports_change_engine_and_keeps_the_bytes` reserves a key with a pending outcome whose `site.engineTarget.adapter` is `frappe` and a live lease, asks the same key, and checks `in_progress`, `change_engine` in the answer and the stored text unchanged. It fails with the fix line reverted (checked once, restored, `cmp` identical).
- L1 fixed in `adapter/engine.py` (`_lost_lease_outcome`, line 1062): the returned stored outcome goes through `_canonical_outcome`, like every other stored-outcome read.
- L2 added: `test_an_outcome_recovery_closed_from_a_pre_rename_pending_record_reports_change_engine` seeds the same legacy pending record with an expired lease, runs `recover_interrupted` (which copies `pend["site"]` into the final outcome), then checks the replay and the lost-lease answer both say `change_engine` and the stored final outcome is unchanged. It fails with the `_acquire` replay line or the `_lost_lease_outcome` line reverted (each checked once, restored).
- Tests: engine adapter files `test_bpl_012_engine_adapter.py` + `test_erp_046_component_binding.py`: 295 passed, 47 subtests; `services/blueprint/tests/adapter`: 385 passed.
- Not checked: a real MariaDB or real engine site; other engine test files.
- Advisor calls this round: 1 (total 2).
