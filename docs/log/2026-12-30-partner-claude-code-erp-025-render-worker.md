# Session log: erp-025-render-worker

Date: 2026-12-30
Author: partner
Tool and model: claude-code / claude-opus-5.5, effort as configured (advisor, four calls)
Plan IDs: ERP-025

## Summary
ERP-025 slice 7c, part 1: the PDF is made in a spawned, locked-down child process (ADR-0145 3.2), and the engine method's render slot store is the real one (3.3), on the site's cache Redis. Receipts only: a statement is still refused with `document_kind_unsupported` before any slot, read or render, until part 2. The route stays off: no gateway handler exists (7e) and no site holds an `act_as_keys` entry. With a valid proof and the internal token the engine now reads a receipt and renders it in the worker; until the Arabic labels are reviewed the production engine answers `unreviewed_arabic_label`.

## Files touched
- apps/engine/change_engine/change_engine/print_formats/render_worker.py (new): the child (no_new_privs, limits, a seccomp filter through ctypes, then WeasyPrint) and the parent (exec in a new session with an empty environment, one wall limit, at most 8 MiB + 1 bytes read, the whole process group killed before the child is reaped).
- apps/engine/change_engine/change_engine/api/render_leases.py (new): the Redis lease store, 2 per tenant site and 4 per engine host, leases expire on the server's clock after 40 s.
- apps/engine/change_engine/change_engine/api/act_as_hook.py: `LEASE_STORE` is the Redis store; the interface comment says a lease expires by itself; a release fault after a reader refusal keeps the reader's code in the log.
- apps/engine/change_engine/change_engine/print_formats/document_reader.py: the PDF through the worker; the statement PDF cap 1,000 to 500 (ADR-0145 3.1).
- apps/engine/change_engine/change_engine/tests/: test_erp_025_render_worker.py and erp_025_render_child.py (new); test_erp_025_act_as_document.py, test_erp_025_act_as_document_real_bench.py, test_erp_025_act_as_real_bench.py, test_erp_025_document_reader.py changed; erp_025_lease_test_wsgi.py removed.
- .github/workflows/tests.yml: the new offline file in the ERP-025 step. infra/dev/docker/run_real_bench_ci.py: the new file in the CE-SEC-005 phase.

## Decisions
- No contract or decision record changes; every proposed value is kept (20 s wall, 20 s CPU, 768 MB, 8 MiB, 2 per tenant, 4 per host, 500 entries).
- Measured on the engine image: the longest permitted 500-entry statement (140-character document numbers) needs 31 s of CPU, over the 20 s limit. Statements do not reach the worker in this part; the cap is settled before part 2 opens them.
- The network is closed by the seccomp filter (namespaces are refused in the container), plus no file writes, the data-only fetcher and an empty environment. The filter supports x86-64 only; on any other processor, or when it does not load, nothing is rendered.
- The test entry with a one-slot store is removed (the #1177 review's L1); the real-engine class serves the normal entry.

## Tests
- Offline: the ERP-025 hook, method, reader and worker files, 160 OK (2 real-render tests skip without WeasyPrint). The production files were written before their tests; 44 changes to copies of the code, covering each group of rules, each went red, as the proof that every check bites.
- Real engine, fresh site, the CE-SEC-005 phase with its limit raised outside the repo for this machine: 176 tests, 1 failure (an older test still expecting `other`, fixed and green on rerun); the worker file (23, including a fresh-process import of every module) and the document class (11) pass on rerun.

## Tokens or cost
Unknown.

## Next step
A different model reviews (Tier 3, RULES 42 security review). Then 7c part 2: the account mapping, the cheap count, the hidden-field refusal and the statement cap decision.
