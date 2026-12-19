# Session log: plt-028-audit-spool-slice-2a

Date: 2026-12-17
Author: partner
Tool and model: claude-code (Claude Opus 5.5, implementation sub-agent; advisor Opus 5.5)
Plan IDs: PLT-028

## Summary
PLT-028 slice 2a, part 1. Eldon's two Lows carried from #789 (items 17 and 22) are fixed, and TX7 key rotation is built in `services/gateway/spool/`. The package is still not wired into `services/gateway/edge/gateway.py`, and that condition stands until recovery step 5 exists. TX3, TX4 and TX12, with the `preauth` plumbing, are also built and tested. They are held back as a patch for a follow-on PR (part 2), kept outside the repo, because the whole slice came to about 650 changed lines against the limit of about 400.

## What was built (docs/specs/gateway-audit-spool.md revision 2.3)
- **Item 17** (#789, Eldon: "`_step4`: a non-corrupt DatabaseError can escape start()"):
  - In step 4, SQLITE_CORRUPT and SQLITE_NOTADB make the file `corrupt` (7.3).
  - Every other error from the verification makes the file `failed_closed` and writes the marker. This includes a non-SQLite error: 4.4 step 4 says "any other failure is a local-volume failure".
  - A failed `usage` rewrite also fails the file closed, unless it is already fenced or corrupt.
  - The advisor found one more way out: `open_intents.seq` has no CHECK, so a planted row with `seq = -1` made the row-MAC check raise `struct.error` out of `start()`, TX2 and TX6. That is now the tamper failure `open_row_seq:<id>`.
  - In every one of these cases, `start()` returns rather than raising.
- **Item 22** (#789, Eldon: "`_transaction`: SQLITE_FULL on COMMIT keeps serving"): the behaviour is kept on purpose, and is now explicit and tested.
  - SQLITE_FULL, before or on COMMIT, rolls back and raises `SpoolFull`. That is a `SpoolError`, so the request gets 503 and the file keeps serving.
  - Basis: spec 7.2 says a full disk rolls back TX1 with 503, and TX2 keeps its row and retries. The 7.4 trigger list names only an I/O error on COMMIT.
  - Added: when a ROLLBACK does not end the transaction, after a COMMIT failure or after any error before COMMIT, nobody can say whether the commit took. The writer would also be stuck answering 503 while reporting ready. Such a file now fails closed (`<tx>_commit_unresolved` or `<tx>_rollback_failed`).
  - The coordinator may override this reading.
- **TX7** (`SpoolFile.rotate_key`):
  - Appends one `key_rotation` record: class `band`, `tenant_id = ''`, `audit_id` null, chained under the old key, and naming the new key in `new_key_id` (a Q-634 field).
  - Then sets `active_key_id` to the new key and adds 1 to usage for `''` and for `'*'` in class `band`.
  - Refused, with nothing written and the file still serving, when the new key id is invalid, already active, does not load, or is longer than 64 encoded bytes. That length is what TX1 reserves; the check moved to `crypto.key_id_ok` so both use it.
- **`rotate_keys(tenant, preauth, new)`** (4.5):
  - Checks that both files are serving and both load the new key before anything is written.
  - Rotates `tenant` first, then `preauth`.
  - A TX7 failure on either file rolls that file back and pages `key_rotation_failed`, naming the files already on the new key. After a partial rotation, each file keeps chaining under its own key, and a retry skips any file already on the new key.
- Shared plumbing: `rows.insert_record` and `_spool_fields` now take `audit_class`, and `audit_id` may be null. `writes.SliceTwoWrites._append` is the one append path for the new transactions.
- No 5.1 admission (K) and no 5.3 floor, the same as TX1 in slice 1. Both come in slice 2b.

## Tests
- New file `services/gateway/tests/test_plt_028_audit_spool_slice2a.py`, 15 tests:
  - Item 17: an I/O error in step 4, any other error in step 4, a failed usage rewrite, and a planted negative `seq`.
  - Item 22: a real full disk via `PRAGMA max_page_count`, FULL injected on COMMIT, and a ROLLBACK that fails after a COMMIT error or after an earlier error.
  - TX7: the chain recomputed independently under the old key; an open row from before the rotation closes after it; a restart with the old key missing gives `key_missing`; the refusals; SIGKILL at DP7 on both sides of COMMIT.
  - GLB-T84: a partial rotation and its retry, plus a page on a `tenant` failure.
  - GLB-T59 is covered in part (the rotation record is under the old key).
- Results (SQLite 3.45.1, Python 3.12.3): the new file plus the slice 1 files, 88 tests OK; `unittest discover -s services/gateway/tests` OK.
- Tests were written first and failed before the code existed.
- Mutation check in a scratch copy, each fix reverted once: 13 mutations on part 1, all caught.
- Repo checks: `check_repo_hygiene.py` OK; `check_docs.py` 0 errors (1 existing warning in an Eldon log); `scan_secrets.py` 0 hits.
- `check_lanes.py` diffs commits only (`git diff --name-only base head`), so it cannot see this uncommitted work and was not a real check here. By path, every change is under `services/gateway/` (partner lane) or `docs/log/` (shared).

## Files touched
- services/gateway/spool/:
  - `writes.py` (new): TX7, `rotate_keys`, `_append`.
  - `spool.py`: items 17 and 22, the mixin, the `_spool_fields` class.
  - `recovery.py`: the `open_row_seq` tamper check.
  - `errors.py`: `SpoolFull`, `is_full`.
  - `crypto.py`: `key_id_ok`.
  - `rows.py`: the `insert_record` class.
  - `__init__.py`.
- services/gateway/tests/test_plt_028_audit_spool_slice2a.py (new).
- This log.

## Decisions
- Item 22: a full disk keeps the file serving (7.2, 7.4). A writer left inside a transaction fails closed. Recorded for the coordinator and Eldon.
- The slice is split to stay near 400 changed lines: part 1 is here; TX3, TX4 and TX12 are part 2.
- `SECURITY_REFUSALS` in part 2 holds only the three codes the spec names: `caller_mismatch`, `tenant_in_payload` and `region_policy_refused`. The spec's "cross-tenant refusal" has no code (spec 10, UNVERIFIED), so no code was invented for it. This needs a line in the spec.

## Not done (slice 2a part 2, slice 2b or later)
- **Part 2**, built and tested, held as a patch:
  - TX3: read outcome, tenant file only.
  - TX4: aggregate, with Q-634 field names; S counts go only to the platform aggregate.
  - TX12: security refusal in both files, without buckets or `R_s`. The other tenant appears in the body only, and `preauth` records carry no identity fields.
  - A step 4 check that `preauth` holds no `write_through` rows.
- **Slice 2b:** 5.1 admission (W, T, G, K, S), the 5.3 guard, the buffer and TX9, buckets and `R_s`.
- **Later:** the fake `AuditStore` and `list_open_intents`, recovery steps 5 and 7, TX5, TX10, TX11, the late file, route classes in the edge, the 4.5 `key_dependents` and retirement probe (GLB-T60, T75), and GLB-T78.
- **For the coordinator:** the PLAN row's "fake `AuditStore`" correction (Eldon's Low 5 on #789). PLAN.md was not edited in this session.

## Tokens or cost
Not measured.

## Next step
Coordinator: open the part 1 PR (Tier 3, with a RULES 42 review by a different model), then apply the part 2 patch as its own PR. PLT-028 slice 2b comes after that.

## Fix round 1 (PR #814, Eldon's line-by-line Option B items 1, 2, 4, 6 and 9; model Opus 5.5)
Base head b2e31e37. Eldon's review Lows folded: N1 and L4 (item 1), L1 (item 2), L5 and L6 (item 4), L2 (item 6), L3 (item 9); also the module docstring title of `spool.py` (Info).
- **Item 1:** `_step4` (usage rewrite) and `_step6` (TX6) catch every `Exception`, so `start()` returns failed_closed with a `.failed` marker. `_transaction` itself is unchanged: an unexpected error still reaches the caller of a write.
- **Item 2:** `_transaction` tests `conn.in_transaction` right after the `EpochFenced` branch. A key failure, a `_Fail` or a corrupt error whose ROLLBACK does not take now ends `failed_closed` with `<tx>_rollback_failed`. Before, a corrupt error in that case ended `corrupt`; both stop the writer.
- **Item 4:** `rotate_key` loads the new key with `KeyRing.fresh` (provider call, no cache) before the writer lock. Inside TX7 a key id that is active, or that any retained record or open row is under, is refused with `RecordRefused`; only then the fresh pair goes into the ring. `rotate_keys` pre-checks both files the same way before either is written. The reuse check sees retained rows only: pruning (later slice) must keep it. `rotate_keys` has a single caller and no cross-file lock (documented).
- **Item 6:** the `active_key_id` skip is inside the `try`; the rotated list goes through `_on_key`, which never raises; the page says "key state unknown" when the failing file is no longer ready, "kept its key" or "is on <key>" otherwise. Docstring corrected.
- **Item 9:** `check_open_row_binding` (key-free) refuses an open-row `seq` that is not an int with 1 <= seq < 2**63 (`open_row_seq:<id>`); the `try` in `check_open_row_mac` stays as backstop.
- **Tests:** 12 new in `FixRoundOneTests` (test_plt_028_audit_spool_slice2a.py). The three test_plt_028 files: 100 tests OK under pytest 9.2.0 (via `uv run --with`) and under `python3 -m unittest` as CI runs them. Each fix was reverted by hand in turn (12 mutations): every one made its new test fail. `check_repo_hygiene.py` OK.
- **Effect on review:** the push voids Eldon's APPROVED at b2e31e37; it needs a fresh approval and a delta line-by-line (Tier 3).
