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

## Fix round 1
Findings from Claude Fable 5.2's round-1 RULES 42 review of #825 at `2512bcb9`: 0 Blocker, 0 High, 2 Medium, 4 Low, 4 Info. Fixed in this PR (RULES 53).

- **M1, fixed.** TX1 now calls `rows.audit_id_unused` first, under the writer lock: `services/gateway/spool/spool.py:304`. TX1 also uses the shared `_check_ids` (`spool.py:300`), so a lone-surrogate id cannot reach the new SQL bind. Test `test_m1_tx1_refuses_an_id_tx3_or_tx12_already_wrote` (`test_plt_028_audit_spool_slice2a.py:552`): TX12 then TX1, and TX3 then TX1, on one id are refused; the file keeps serving and a restart is ready.
- **M2, fixed.** TX12 per-field bounds (`rows.py:138`, constants at `constants.py:93-100`, provisional D1, SEC-008 owns them):
  - `reason` is the gateway's own text, so it is refused over 256 encoded bytes, as in TX2.
  - `named_tenant_id` and `idempotency_key` are the requester's. A value that is not a well-formed tenant id (the `metering.TENANT_ID_RE` pattern) or an `idempotency_key` over 256 encoded bytes, not text, or not UTF-8 is written as the fixed placeholder `-malformed-`. The placeholder cannot match the tenant pattern. The security record is still written.
  - Test `test_m2_requester_fields_become_a_placeholder_and_the_record_is_written` (`:563`) covers both files. It also checks that the spool's pattern equals metering's.
- **L1, fixed.** The I2 discard also requires that no retained row is under the key (`writes.py:136`). Test `test_l1_a_late_discard_keeps_a_key_another_rotation_used` (`:587`) forces the review's interleaving: A's failed rotation discard is deferred while B rotates to k2, an intent is written and C rotates to k3. After that, k2 is made unloadable and TX2 still closes the row from the cached pair.
- **L2, fixed.** Test `test_l2_nested_values_and_bad_windows_refused` (`:609`): a nested `route`, `reason`, list `method` or nested `memberRef` is refused, and an empty or non-text TX4 window is refused.
  - **Change from the review's suggestion:** a nested `named_tenant_id` is now written as the placeholder (M2), not refused. The M2 test asserts that `sub` is absent from the body, which still kills the mutation.
- **L3, docstring.** `writes.py:56` says the gap. Open question for slice 2b (not filed: `docs/open-questions.md` is outside this task's paths): a security refusal found after TX1 on the same request is closed by TX2 as `write_through`, so it never reaches the platform security stream (6.8). The options are TX2 carrying the code, or a second id for TX12.
- **L4, fixed.** A non-text `code` is refused (`writes.py:58`). An `audit_id` that does not encode as UTF-8 is refused in `_check_audit_id` (`writes.py:142`), which TX1, TX2, TX3 and TX12 all call. Test `test_l4_bad_code_and_ids_are_spool_refusals` (`:622`).
- **Info:**
  - I3: `_classify` docstring softened (`spool.py:592`).
  - I4: comment reflowed (`spool.py:378`).
  - Slice 2b, not done here:
    - I1: `role_ids` and `role_store_version` stay in the `preauth` allow list (SEC-008 owns the shape).
    - I2: TX4 window format, start before end, empty `counts`; the 16-pair platform aggregate shape (Q-634).
    - Route and identity fields in TX12 are still unbounded, so a TX12 can still exceed 4,096 bytes and give `BodyTooLarge`. A full fit guarantee comes with the SEC-008 field maximums.

**Tests.**
- `python3 -m unittest discover -s services/gateway/tests -t .` with `PYTHONPATH=services:services/blueprint/events`: 322 run, OK (5 skipped, 1 expected failure).
- The CI form, `REQUIRE_EVSTREAM_TESTS=1` under `uvx --with jsonschema --python 3.12`: 322 run, OK (1 expected failure).

**Mutation checks.** Each fix was removed on the file in place, its test run, and the file restored from a scratch copy outside the repo; `cmp` confirmed each restore.
- **Killed:**
  - M1 (the `audit_id_unused` call in TX1).
  - M2 (the `named_tenant_id` placeholder, the `idempotency_key` placeholder, the `reason` cap).
  - L1 (the `_key_used` guard).
  - L2 (the scalar check in `security_fields`, the window check).
  - L4 (the `str` check on `code`, the UTF-8 check on `audit_id`).
- **Survived, and removed as redundant:** a UTF-8 check on `tenant_id`. The body encode already refuses a lone-surrogate tenant before any SQL bind, so that check was dropped; the test still covers the case.

**Lint:** `uvx ruff check` on the five touched files: the 8 new B023 hits (lambdas in a loop in the new L4 test) were rewritten. Two new RUF100 hits remain, on the two added test imports, which keep the file's `# noqa: E402` style. Every other hit is pre-existing (import order, `UP035`, `S110`).

**Size:** this round 183 changed lines in code and tests; the whole PR against the merge base, excluding the log, 554 (516 + / 38 -).

**Advisor calls:** 2 (Opus 5.5), one before the approach and one before done. The first pointed out three things:
- the M1 and L4 interaction, so TX1 now uses the shared id check;
- placeholder, not refusal, for the requester's fields;
- the M2 and L2 conflict on a nested `named_tenant_id`.

Model: Claude Opus 5.5.

## Fix round 2: Eldon's line-by-line change items (head 15f9ff0d)

Eldon's ADR-0031 record at 15f9ff0d asked for five changes (items 6, 9, 16, 17, 20); all other items accepted. His model review (Sonnet 5.5, APPROVE) gave Lows N1 to N4; N1 is item 6, N3 is folded in, N2 is left for slice 2b, N4 is an open-question item for the coordinator.

- **Item 6 (and N1), done.** `rows.AUDIT_ID_USED_SQL` (`rows.py:37`) adds `AND phase IN ('intent','outcome')` to the `records` half, so it searches the partial index `records_audit_phase` instead of scanning `records` under the writer lock. The docstring (`rows.py:41`) says TX11 (which writes `reconcile`) and pruning must revisit it. Nothing is lost today: only `reconcile` rows drop out and no code writes one. Test `test_item6_audit_id_lookup_searches_the_index` runs `EXPLAIN QUERY PLAN` on the same constant: the index is named and no `SCAN records` appears. The TX2 lookup (`spool.py:372`) was not asked for and is unchanged.
- **Item 9, done.** `constants.UNVERIFIED_SECURITY_FIELDS` (`constants.py:94`) is the route fields without `role_ids` and `role_store_version`, plus the security fields; `security_fields` uses it when `verified` is false (`rows.py:163`). Test `test_item9_preauth_refuses_role_fields`: `preauth` refuses each, nothing written; the tenant file still writes both.
- **Items 16 and 20, done, one helper.** `rows.check_tenant_id(tenant_id, allow_empty=...)` (`rows.py:52`): text and a `re.fullmatch` of `TENANT_ID_PATTERN`, or `''` where allowed. `write_aggregate` calls it with `''` allowed (`writes.py:41`); `_check_ids` with `''` allowed only in `preauth` (`writes.py:148`). `_check_ids` also guards TX1, so TX1 is now stricter too (a tenant id outside the pattern is refused). Tests `test_item16_aggregate_tenant_id_full_match_or_empty` and `test_item20_check_ids_tenant_id_full_match_empty_only_in_preauth`: `t-1`, `t1\n`, 65 characters, `é`, `*`, a leading space, a lone surrogate, `None`, `7` refused with nothing written; 64 characters accepted; `''` accepted in `preauth` and TX4, refused in the tenant file (TX1, TX3, TX12).
- **Item 17, drafted, not filed.** This task may not edit `docs/open-questions.md`; the exact entry text (with N4's cross-tenant code) is in the coordinator's result file for the coordinator to file.
- **N3, done.** The `reason` cap applies only when `reason` is not None (`rows.py:165`), as TX2 already accepts. This is the one acceptance change of the round. Test `test_n3_null_reason_is_written`.

**Tests.** `PYTHONPATH=services:services/blueprint/events python3 -m unittest discover -s services/gateway/tests`: 327 run, OK (5 skipped, 1 expected failure). PLT-028 files 125 OK; `test_plt_011_slice2` 54 OK. The CI form (`REQUIRE_EVSTREAM_TESTS=1` under `uvx --with jsonschema --python 3.12`): 327 run, OK (1 expected failure).

**Mutation checks** (each fix removed in place, the new tests run, the file restored and `cmp` checked): all killed. The `phase` condition dropped; the role fields put back in the unverified list; the TX4 check removed; `''` allowed in the tenant file; `fullmatch` replaced by `match` with `$` (killed by `t1\n`); the N3 `is not None` reverted.

**Checks.** `check_docs.py` 0 errors (1 old warning in an Eldon log), `scan_secrets.py` 0 hits, `check_repo_hygiene.py` OK. `uvx ruff check`: the one new F401 (an unused import after item 9) was removed; one new RUF100 on the added test import keeps the file's `# noqa: E402` style.

**Size:** this round 106 changed lines in code and tests; the whole PR against the merge base, excluding the log, 636 (598 + / 38 -).

**Advisor calls:** 2 (Opus 5.5), one before the approach and one before done.

Model: Claude Opus 5.5.
