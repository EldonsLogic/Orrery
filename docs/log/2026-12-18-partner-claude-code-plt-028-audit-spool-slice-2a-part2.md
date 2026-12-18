# Session log: plt-028-audit-spool-slice-2a-part2

Date: 2026-12-18
Author: partner
Tool and model: claude-code, Model: Claude Opus 5.5
Plan IDs: PLT-028

## Summary
Gateway audit spool slice 2a part 2 on current main (after #814 and its review fixes): TX3 read outcome, TX4 aggregate, TX12 security refusal and the preauth `write_through` check in recovery step 4. Also folded in Eldon's two #814 Infos and the three #818 test Lows. The spool is still not wired into `services/gateway/edge/gateway.py`.

## What was built
- **TX3** `write_read_outcome(audit_id, tenant_id, fields, outcome)`: writes to the tenant file only, class `write_through`, phase `outcome`. Identity and route fields go through the TX1 allow list. Outcome fields go through the TX2 bounds. A null status and `unknown_after_restart` are refused. An `audit_id` already in `records` or `open_intents` is refused (otherwise the next start fails the file closed).
- **TX4** `write_aggregate(tenant_id, window_start, window_end, counts)`: class `band`, `audit_id` null, `tenant_id` a tenant or `''` (platform). `counts` is `{path: {reason: int >= 0}}` over the 5.1 paths. S counts go only in the platform aggregate (6.8). The field names are provisional (Q-634).
- **TX12** `write_security_refusal(audit_id, tenant_id, code, fields)`: class `security`, phase `outcome`, the code stored as `error_code`.
  - The code must be in `SECURITY_REFUSALS`: `caller_mismatch`, `tenant_in_payload` or `region_policy_refused`.
  - The spec's "cross-tenant refusal" has no code yet (spec 10, UNVERIFIED), so none was invented.
  - The other tenant goes in `named_tenant_id`, in the body only.
  - `preauth` accepts no identity fields, because identity is unverified there.
  - Buckets and `R_s` come in slice 2b.
- **Step 4:** a `preauth` file holding any `write_through` record fails closed with `preauth_has_write_through:<seq>`.
- **Source:** the held patch, written on part 1 before the #814 review fixes, had already been run with `patch -p1` in this worktree when I started. Every `.orig` file matched HEAD. I applied the one rejected hunk (test imports and `ROUTE`) by hand and moved the `.orig` and `.rej` leftovers out of the worktree. None of the #814 review fixes on main were changed by the patch (diff read hunk by hunk).

## #814 and #818 items folded in
- **#814 Info I1** (`spool.py`, `_transaction`): a failed ROLLBACK now gives the reason `<tx>_rollback_failed:<what failed first>`. The suffix is the tamper reason for a `_Fail`, the SQLite error name for a SQLite error, and the type name for anything else. It never carries other exception text, because a refusal message can name audit or key ids and the reason goes into the `.failed` marker and the page. The `in_transaction` branch is still checked first (#814 item 2).
- **#814 Info I2** (`writes.py`, `rotate_key`; `crypto.py`, `KeyRing.discard`): when a TX7 that installed the new key's pair does not commit, the pair is dropped. The drop only happens if the file is serving and its committed `active_key_id` is not the new key. So an error after COMMIT (for example from the `tx7.after_commit` hook) keeps the key, and a refused reuse of an already-used key keeps that key's pair. Cleanup never masks the TX7 error. The no-eviction comments in `spool.py` and `writes.py` were updated to match. The ring is per file (`spool.py:104`), so one file's eviction never touches the other's. Eldon also suggested installing after COMMIT instead. I kept the install inside TX7 with eviction on failure, as the brief asked: a later write then chains under exactly the pair that was checked before the transaction, and there is no window between COMMIT and install in which another writer could load the key lazily.
- **#818 Low 1 (pin 100) and Info 3 (hang):** both had the same cause. The over-cap test built `_nested(MAX_NESTING_DEPTH + 1)` from the imported constant, so with the cap raised to 10**9 the test itself tried to build a list a billion levels deep. The tests now use the literals 101 and 100, and a new test pins `MAX_NESTING_DEPTH == 100`. `router.py` is unchanged.
- **#818 Low 2:** I replaced the vacuous `retryable` assertion. The test now checks one hold, charged once with the hold's tokens, and nothing left held. The wire `retryable` flag is set where the refusal is mapped (the Operate port), outside this package and outside my paths.

## Tests and results
- `python3 -m unittest discover -s services/gateway/tests -t .`, with `PYTHONPATH=services:services/blueprint/events`: 317 run, OK, 5 skipped, 1 expected failure.
- The same run with `REQUIRE_EVSTREAM_TESTS=1` (the CI form, `tests.yml:276`) gives 1 failure and 5 errors. All of them are in files I did not touch (`test_gateway_metering`, `test_plt_037_usage_events`, `test_sec_004_gateway_isolation`), and all say `evstream/jsonschema required`, which is not installed on this machine. CI installs it. Rerun in the CI env with `uvx --with jsonschema --python 3.12` and `REQUIRE_EVSTREAM_TESTS=1`: 317 run, OK (1 expected failure, none skipped).
- `test_plt_028_audit_spool_slice2a`: 42 tests (part 1 had 15). The three PLT-028 files together: 111 OK. `test_plt_011_slice2`: 54 OK.
- **Mutation checks**, each run in a scratch copy and then thrown away:
  - **Killed:**
    - TX3 duplicate-id check removed.
    - `audit_id_unused` with its `records` half dropped.
    - TX12 unknown-code refusal removed.
    - Preauth `write_through` step-4 check removed.
    - I1 suffix removed.
    - I1 using `str(exc)` for every error.
    - I2 discard never called.
    - I2 `installed` guard removed: it first survived, so I added `test_i2_refused_reuse_keeps_the_used_key`.
    - I2 active-key condition removed.
    - #818 cap 100 to 101 (0.2 s).
    - #818 cap to 10**9 (1.3 s, before this a hang).
    - #818 depth check deleted.
    - #818 non-transport failure charged 0 tokens: the new assertion kills it, the old test did not.
  - **Survives, expected:** `audit_id_unused` with its `open_intents` half dropped. TX1 also writes the intent record, and nothing is pruned yet, so an id in `open_intents` is always in `records` too. That half guards pruning, which comes in a later slice. The test docstring says so.
- Repo checks: `check_docs.py` 0 errors (1 old warning in an Eldon log of 2026-12-07); `scan_secrets.py` 0 hits; `check_repo_hygiene.py` OK. `check_lanes.py` diffs commits only (`--base`), so it cannot see this uncommitted work; run it on the commit. By path, every change is under `services/gateway/` (partner lane) or `docs/log/`.
- Environment: Python 3.12.3, SQLite 3.45.1.

## Files touched
- `services/gateway/spool/constants.py`, `rows.py`, `writes.py`, `recovery.py`, `spool.py`, `crypto.py`: TX3, TX4, TX12, the step 4 check, I1, I2.
- `services/gateway/tests/test_plt_028_audit_spool_slice2a.py`: part 2 tests and the I1, I2 and duplicate-id tests.
- `services/gateway/tests/test_plt_011_slice2.py`: the #818 Lows, tests only.

## Decisions
- None new. Still open from part 1: the coordinator's call on item 22 (SQLITE_FULL on COMMIT keeps serving, spec 7.2 and 7.4). Also open: a spec line naming the cross-tenant refusal code (Eldon).

## Advisor calls
2 (Opus-class): one before the approach and one before done. The first call led to the literal-depth fix for #818, the store-based replacement for `retryable`, the two-sided duplicate-id cases, the classification-only I1 suffix and the condition on the committed key for I2.

## Tokens or cost
Unknown.

## Next step
PLT-028 slice 2b: 5.1 admission (W, T, G, K, S), the 5.3 guard, the buffer and TX9, TX12 buckets and `R_s`. Do not wire the spool into `edge/gateway.py` until recovery step 5 exists.
