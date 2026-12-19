# Gateway audit spool (PLT-028)

The local, durable audit record of one gateway instance. Specification: [gateway-audit-spool.md](../../../docs/specs/gateway-audit-spool.md); section numbers below refer to it. Tests: `services/gateway/tests/test_plt_028_*`.

**Nothing imports this package yet.** Each module's docstring says what it builds.

## Conditions before it is wired into the gateway
Every one must be met, or changed by the spec owner, first.

1. **Recovery step 5 (4.4):** the store comparison at start (#789, comment 7813300731).
2. **Security refusals (TX12), the two open questions:** Q-910 (a refusal found after TX1 has used the id) and Q-911 (no code for a cross-tenant refusal).
3. **Path S before the lock (3, 5.2 step 1):** the per-source and per-file buckets, and the check of `R_s` on the in-memory mirror. Today `R_s` and the 16 MiB floor hold, but only under the writer lock, so a flood still queues for it and can fill `R_s` faster than 8 per second.
4. **The TX12 caller (3):** when the record is not written, it sends the request's own refusal (never 503 or 429), counts it for the platform aggregate only, and pages `security_refusal_unrecorded` at most once per file per minute. The spool raises and counts admission refusals; it does not page them, and it does not count a file that is not serving or an I/O error.
5. **Path R, the buffer and TX9 (5.1, 5.2): built** (`buffer.py`), with the tenant share and every `ord` limit counting the buffer. The wiring must call `start_flusher()` once the file is started (before that, path R only counts) and `close()` at shutdown. **Not built:** the 60 s aggregate loop that writes the refusal counts; they are in memory only. Counts for class S go only into the platform aggregate (5.2 step 5), never under a tenant, and one refusal counted by both the spool and the caller is written once.
6. **The cap of 8 write-through requests in flight per tenant (5.4): built.** The wiring must call `begin_read` when a TX3 read starts, and `end_read` when one ends without `write_read_outcome`. A write keeps its place until `write_outcome` commits, so every started handler must end in one, also when it raises; eight that never do block that tenant's write-through requests until a restart.
7. **`writes_ready` and the stop markers (4.8),** checked by W and T.
8. **The `preauth` volume floor (5.3):** it must add 8 KiB for each open row of the `tenant` file. The `preauth` file cannot see those rows, so its floor is short by about 2 MiB at 256 requests in flight.
9. **The WAL against the `preauth` file cap (1, 5.3), before any long read (PLT-032):** `journal_size_limit` and that cap are both 64 MiB, and the cap counts the WAL. After a long read the WAL is cut to 64 MiB, not to zero, so `preauth` stays over its cap until it is closed. The spec owner decides.
10. **A signal for guard refusals:** `guard_unreadable`, `file_cap` and `volume_floor` refuse writes while the file still reports ready. Only `refusal_counts()` shows it; add a metric or a page.
11. **The parts of the spec still not built:** pruning after the store confirms (TX5; without it the file only fills), the late file (TX10; until then the buffered records of a failed `tenant` file, or of a shutdown that cannot flush in 30 s, are paged and then lost with the process), the in-memory retry of a failed TX2 (4.2), the sign-in window of 4.6 (path R refuses a sign-in record like any other), reconcile and recovery step 7 (TX11, 4.4).
12. **The file cap after pruning (5.3):** `auto_vacuum` is not set, so deleting rows (TX5) never shrinks `size(db)`, and once `size(db) + size(wal)` passes the cap every write is refused with `file_cap` until a manual `VACUUM`; the spec owner chooses between measuring live pages (`page_count - freelist_count`) and `auto_vacuum=INCREMENTAL` set when the file is created.
