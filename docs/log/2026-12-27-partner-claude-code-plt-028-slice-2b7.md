# Session log: plt-028-slice-2b7

Date: 2026-12-27
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (author of the code); committed by the coordinator (Claude Opus 5.6)
Plan IDs: PLT-028

## Summary
Slice 2b-7 of the gateway audit spool (first slice of the rest of the row): the in-memory retry of a failed TX2 (spec 4.2, 7.2) and `report_confirmed` with the 30 s alert (6.5, 5.2 step 2). Nothing is wired; the late file (TX10) is the next slice.

## Files touched
- `services/gateway/spool/outcomes.py` (new): `record_outcome`, the wiring's TX2. The outcome is kept from the first attempt until a TX2 commits it; each attempt re-checks under the writer lock that it is still kept, so it is written once. While serving: an outcome that failed once is retried 0.1 s to 5 s, oldest first, one failure to the back (a first attempt in progress is not due); once stopped (F4): held for TX10 and paged.
- `services/gateway/spool/confirm.py` (new): `report_confirmed(stream, monotonic_time)`; `spool_unconfirmed` after 30 s, a page after 300 s (P), once per stretch; refuses nothing.
- `spool.py`: `write_outcome` refuses a kept id; the first attempt's `ts` is kept; the look after COMMIT marks its error, so a committed outcome is never held; stop and close page what is held or left. `buffer.py`: the flusher retries on the outcomes' own schedule (TX9's interval and backoff kept apart, tested) and raises the alert; the graceful stop retries outcomes and flushes within one 30 s. `ledger.py`: (P) TX1 refused with 256 writes in flight (`writes_in_flight_cap`). `constants.py`: the numbers.
- README condition 11: the two parts are built; what the wiring must call. The spec has no line that became untrue.
- Tests: new `test_plt_028_audit_spool_slice2b7.py` (28 tests; GLB-T63 TX2 half, GLB-T81).

## Checks
Each guard shown red by switching it off (24 one-line breaks, each red by a named test, one by a timeout). All 21 `test_plt_028_audit_spool*` files and `test_edge_gateway`: 606 tests OK. compileall OK; check_docs 0 errors (1 old warning); scan_secrets 0 hits; check_repo_hygiene OK. Two advisor calls; the second found two flusher scheduling bugs and a due-time bug, fixed with red-first tests.

## Questions (recommended answer in the PR text)
1. `report_confirmed` has no sequence number in 6.5 (gaps and "beyond the last row" are `apply_ack`'s). 2. A report refused while the file may not forward. 3. The alert with no rows waiting. 4. (P) 256 writes in flight per file, refused at TX1. 5. Corrupt and fenced files hold outcomes as `failed_closed` does. 6. The 300 s page and event names (P). 7. The first retry at the flusher's next wake.

## Next step
Review of this slice (Eldon's line-by-line, RULES 42); then slice 2: writing the late file (TX10, `late_rows`), which consumes the held outcomes.

## Fix round 1 (review of f249df6f9, RULES 42 FAIL on M1, M2; builder Claude Opus 5.5, coordinator 322)
- M1 `confirm.py`: one rule (`THRESHOLDS`) for the report and the flusher; a report keeps each raised event its own age still passes; `spool_confirmed` only when the last clears. M2: README conditions 6 and 11 and the `record_outcome` docstring: one call per write, the id final after it; closed ids not remembered (question). L1: `outcome_refused` page for refused fields. L2: a `BaseException` in the first attempt is scheduled, then re-raised. L4: wording (5 s `busy_timeout`). Open Lows: L3, L5 to L8.
- Tests: 4 new (32 in the file); 7 new one-line breaks, each red. Residual: reports every 5 s whose times are 25 to 30 s old still flap.

## Fix-check (Claude Sonnet 5.5, high effort)
RULES 42 PASS; M1 and M2 fixed, L1, L2 and L4 fixed; nothing of Medium or more open. For the TX10 slice: an interrupt right after COMMIT leaves an outcome that is written and still counted as held, so TX10 must look for it before it writes. The checker's advisor call was refused by a rate limit, so it had no advisor answer.
