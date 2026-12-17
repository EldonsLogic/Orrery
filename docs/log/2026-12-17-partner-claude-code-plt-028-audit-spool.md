# Session log: plt-028-audit-spool

Date: 2026-12-17
Author: partner
Tool and model: claude-code (Claude Opus 5.5, implementation sub-agent)
Plan IDs: PLT-028

## Summary
Slice 1 built (below) after the coordinator approved the proposed slice. Earlier in the session the builder had stopped before code: PLT-028 rests on ADR-0069, which is still Proposed, and on seven open questions for Eldon (Q-629 to Q-634, Q-646) that the spec (docs/specs/gateway-audit-spool.md section 11) lists against it. Nothing in services/gateway/ was changed. A slice 1 that avoids the open questions is proposed below for the coordinator to approve or refuse.

## What was checked
- PLAN row PLT-028: `doing`, owner partner; depends on PLT-027 (`done`).
- ADR-0069: `Status: Proposed`. PLT-052 ("amend ADR-0069 before acceptance") depends on PLT-028, which suggests code was meant to land before acceptance, but no rule in docs/RULES.md or docs/GATES.md says so explicitly.
- Spec: revision 2.3, PR #335 merged 2026-11-27 with Eldon's APPROVED review at a0a5789. Section 11 still lists Q-629 to Q-634 and Q-646 as open; docs/open-questions.md shows them open; no log from 2026-11-27 on answers them. Q-614, Q-675 and Q-676 are answered.
- Existing code: no spool code in services/gateway/ (only the PLT-024 in-memory audit in `edge/gateway.py`).
- Open PRs touching services/gateway/: #781 (QA-023 audit-id test flake) only; it does not touch a spool.

## Open questions and what each would change
| Q | Plain words | Spec part it changes | Blocks slice 1? |
|---|---|---|---|
| Q-631 | Agree the unit model (65,536 units), shares on reads and denials, refusals kept only as aggregates | 5.1 admission limits | Only the numbers; kept as constants |
| Q-634 | Ratify the chain key label, `chain` kept out of `body`, aggregate and rotation record shapes | 1 (labels, record bytes) | Only the labels; kept as constants |
| Q-629 | Per-volume key exception vs per-tenant data keys | 9 (M6), `secure_delete`, WAL truncation | No (volume encryption is not in a local slice) |
| Q-630 | Is the store's open-intent list complete at one version, filterable by class | 4.4 step 7 | No (slice 2) |
| Q-633 | What the store marks for a retired instance's open intents | 7.3, 7.4 drain | No (slice 2) |
| Q-646 | May the store take one late outcome directly | 4.2 late path | No (slice 2) |
| Q-632 | Secret inventory ids for the spool keys | ADR-0038 inventory | No (no real key in a fake-store slice) |

## Proposed slice 1 (needs the coordinator's go)
A standalone `services/gateway/spool/` package, not wired into `edge/gateway.py`, so the existing audit sink and its refusals are untouched: section 2 schema; pragmas set and read back; SQLite 3.37 or later check; `flock`; TX0 epoch fencing; the first key of a fresh file; TX1 and TX2 with chain, open-row MAC, column binding and the 4 KiB ceiling; recovery steps 1 to 4 and 6 (TX6) with the `usage` recompute; the 4.7 comparison as a pure function (`compare_snapshot` on dataclasses; no fake `AuditStore` yet, see Not built); key labels and every (P) number in one constants module; crash hooks refused in production (ADR-0041 pattern). Tests: GLB-T01, T02, T08, T30, T31, T46, T50, T58, T64, T65, T70, T72, T79.

## Slice 2 and later
Buffer and TX9; full 5.1 admission and 5.3 guard; `preauth`, TX12 and its buckets; rotation (TX7); late file and TX10; `apply_ack` (TX5) and `read_batch`; recovery steps 5 and 7, 4.8 markers and TX11; route classes in the edge core (GLB-T82, T98). GLB-T78 (power-loss gate) needs a VM on the production volume type and cannot pass in a sandbox.

## Slice 1 build (coordinator approved the proposal above)
Standalone package `services/gateway/spool/`, not wired into `services/gateway/edge/gateway.py`; the PLT-024 audit sink and its refusals are unchanged. Built per docs/specs/gateway-audit-spool.md revision 2.3:
- Section 2 schema for `tenant` and `preauth` (`schema.py`), STRICT, every CHECK as written.
- Section 1: SQLite 3.37 or later checked before any file is touched; every pragma set and read back (start refuses on a mismatch); canonical body (sorted keys, `,` `:`, UTF-8, no NaN) with the 4,096-byte ceiling (write failure, never truncated); `K_chain` and `K_mac` derivation, chain and open-row MAC exactly as written; column binding.
- 4.4 step 1 (`fcntl.flock`, exclusive, non-blocking), step 2 (`.failed` marker, late file present, quick_check, schema version, owner instance and stream; an empty or unreadable file is `corrupt` and left as it was), step 3 (TX0), step 4 (key-free checks first: binding, key sequence, seq contiguity and head, open rows against their retained intents, a retained intent with no outcome and no open row; then chain and `row_mac` under every key that loads; `key_missing` only when that is the sole fault; a `usage` mismatch alone is rewritten and paged), step 6 (TX6 per open row in seq order; a failure stops there and fails closed).
- First key of a fresh file (F9): the current key must load before anything is created; schema, `owner` (epoch 1) and `checkpoint` in one transaction.
- TX1 and TX2 (`BEGIN IMMEDIATE`, epoch read first, a mismatch stops the writer for good, explicit `ROLLBACK`, an I/O error on `COMMIT` fails the file closed). TX2 takes tenant and identity from the verified open row, never from the caller, and refuses a null status or `unknown_after_restart`. An absent row, bad MAC or broken binding at TX2 fails the file closed and writes `<name>.failed` (file and directory fsynced).
- 4.7 comparison as a pure function (`compare.py`).
- Crash hooks only with `environment` in dev or test (ADR-0041 pattern); production is the default and refuses them.
- Values touched by open questions are named constants in `constants.py`: Q-634 (derivation labels, `key_rotation` new-key field), Q-631 (unit costs). Copied identity and route fields are provisional (D1, SEC-008). Nothing depends on Q-629, Q-630, Q-632, Q-633 or Q-646. Keys come from a test fake derived from a fixed public seed; no real key, no secret inventory id.

Tests: `services/gateway/tests/test_plt_028_audit_spool.py`, 43 tests, stdlib unittest, all pass locally (SQLite 3.45.1, Python 3.12.3). Chains and MACs are recomputed in the test from the section 1 formulas. Covered: GLB-T01, T02, T08 (flock and epoch), T30, T31, T46, T50 (including an intent whose recovery outcome would exceed the ceiling), T58, T64, T65, T70, T72 (tenant and audit_id swaps at TX2 and at start), T79 (pragmas, first key), T101 (with a hand-built `key_rotation` record: a missing old key alone gives `key_missing`, a chain edit under the loaded key fails closed), F7 (COMMIT I/O error, simulated), `preauth` never holds open rows, `local_snapshot` against 4.7, old SQLite refused, hooks refused in production. Every fail-closed test asserts its reason. CI: no workflow change; the existing `unittest discover -s services/gateway/tests` step picks the file up.

Not built (slice 2 or later): admission and limits (5.1 to 5.4), buffer and TX9, TX3, TX4, TX5 (`apply_ack`), TX7 rotation, TX10 and the late file (its presence only fails the file closed), TX11, TX12, `preauth` admission, recovery steps 5 and 7, the 4.8 `wt_stopped` markers, `store_mismatch` for a fresh file under a used `instance_id` (T80), the fake `AuditStore` (`list_open_intents` would encode an answer to Q-630), the read connection, the 5 s marker retry (6.5), WAL truncation (M6), route classes in the edge. GLB-T78 (power loss) needs a VM on the production volume type.

## Files touched
- services/gateway/spool/ (new): `__init__.py`, `constants.py`, `schema.py`, `crypto.py`, `errors.py`, `rows.py`, `recovery.py`, `compare.py`, `spool.py`.
- services/gateway/tests/test_plt_028_audit_spool.py (new).
- docs/log/2026-12-17-partner-claude-code-plt-028-audit-spool.md: this log.

## Decisions
- Coordinator approved slice 1 as proposed. No answers to Q-629 to Q-634 or Q-646 were assumed; affected values are named constants.
- A retained write-through intent with neither an outcome nor an open row fails the file closed at start (7.4 "a missing open row"), not only a usage rewrite.
- The presence of `spool-late.db` fails the tenant file closed until the late file exists in slice 2.
- TX1 also refuses an intent whose recovery outcome (TX6, with the widest `seq`) would exceed 4,096 bytes; otherwise one crash with such a row open would fail the file closed at every later start. This stands in for SEC-008's per-field maximum lengths (D1). Every accepted body must also round-trip as canonical JSON, so the step 4 check cannot fail on it later. Found by the advisor before done.

## Tokens or cost
Unknown. Advisor calls: 1 before the stop; in the build, 1 before the approach and 1 before done (it found the recovery-outcome ceiling defect and coverage gaps, all fixed).

## Next step
Coordinator opens the PR (PLT-028 slice 1). Tier 3: Eldon's line-by-line review and a RULES 42 security review by a different model before merge. ADR-0069 is still Proposed and Q-629 to Q-634 and Q-646 are open.

## Fix round 1 (RULES 42 review round 1, Claude Fable 5.2, PASS with 6 Medium and 10 Low)
Implementation sub-agent, Claude Opus 5.5. Every fix has a test written first and shown failing on the unfixed code: of the first 27 new tests, 19 failed there; the other 8 are mutation-kill tests for checks that already existed. Two kill tests and the M3 bypass test were added later; the bypass test and the surrogate case were each shown failing first. The new file has 30 tests.
- M1: a stop now runs in a fixed order: state set, connection closed, `.failed` marker written, then the page. A pager error is recorded, never raised. Any OSError while writing the marker pages `failed_marker_unwritten` and no longer escapes.
- M2: SQLITE_CORRUPT and SQLITE_NOTADB (by primary code) on any statement, on COMMIT or in step 4 make the file `corrupt`: the writer stops and a page goes out (new `SpoolCorrupt`, a `SpoolNotServing`).
- M3: TX2 runs the key-free checks (binding, retained intent, outcome present) before it loads the key, and an open row whose key does not load at TX2 fails closed (`open_row_key_unavailable`), which also covers an intent edited the same way or pruned. Invalid UTF-8 in any TEXT column fails closed at TX2 and at start (strict `text_factory`).
- M4: the connection sets `SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE`, so a corrupt or failed file keeps its bytes and its WAL. Only a `serving` file is checkpointed (`wal_checkpoint(TRUNCATE)`) on `close()`. Start refuses on a Python without `setconfig` (CI uses 3.12).
- M5: outcome fields are typed and bounded (provisional, D1; SEC-008 owns the maximums): status 100 to 599, latency_ms 0 to 2^31-1, and encoded caps of reason 256, error_code 64 and upstream_correlation 256 bytes. TX1 reserves room for the outcome with every field at its bound, the widest `seq` and a 64-byte key id (L1). The header limit on `idempotency-key` in `services/gateway/edge` is outside this PR; it is now bounded by that reservation.
- M6 and L6: TX1 takes an allow list (identity and route fields), scalar values only, `role_ids` a list of strings. New tests prove the checks the review found unproven. In a scratch copy, 33 deliberate breaks: 32 caught. The survivor is the `security -> outcome` CHECK, which the other two CHECKs imply. Not targeted, with the reviewer's own reasons: the two `compare.py` survivors (a later branch also refuses) and `BEGIN IMMEDIATE` (hard to test).
- Lows fixed: L1 (64-byte active key id), L2 (`lstat` for the marker and the late file), L3 (I/O matched by primary code), L4 (`local_snapshot` needs `serving` and returns `prune_receipt_version`), L5 (database created 0600; WAL and shm follow), L7 (`sqlite_schema` must equal the DDL's), L8 (URI path fully quoted), L9 (SQLite version override only in dev or test). L10 is left open: the spec and the code must be aligned, and today the code fails in the safe direction.
- Existing tests changed without weakening any check: `test_sqlite_older...` passes `environment="test"` (L9); `test_record_over_ceiling...` pads an allowed field and checks the exact 4,096 boundary on the encoder, because no TX1 intent can reach 4,096 bytes now; the ceiling probe uses the new reservation; T64 also compares the bytes after `close()`.
- Files: `services/gateway/spool/` (all modules but `__init__` exports one new error), `services/gateway/tests/test_plt_028_audit_spool.py`, new `services/gateway/tests/test_plt_028_audit_spool_checks.py` (found by the existing discover step; no workflow change).
- Checks: 73 spool tests pass (Python 3.12.3, SQLite 3.45.1); `compileall services/gateway` OK; `check_repo_hygiene.py` OK. Advisor calls in this round: 2.

- Coordinator 172: line 30 above said a fake `AuditStore` was built; it was not (Eldon's review Low 5). Corrected in place there, because that line is this PR's own unmerged text; the plan row wording is left for the PLT-028 slice 2 PR.
