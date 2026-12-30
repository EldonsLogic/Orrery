# Session log: qa-018-tenant-bench

Date: 2026-12-30
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (writer W24 for coordinator coord-1230-2035)
Plan IDs: QA-018

Cross-lane: approved by partner (2026-12-30 19:02Z, #950 comment 8231591221)

## Summary
The tenant acceptance test on the real engine: four companies on fresh sites and three wrong setups that must be caught by name, in a CI job of its own.

## Steps
1. Read the plan (coordinator's brief), the runner, the ERP-013 bench runner, the ERP-014 probe, proofs 2 and 5, the ledger settings step, and the engine source at the pinned tags (frappe 15.131.0, erpnext 15.129.2).
2. Wrote the offline tests, then the port, the in-bench program, the runner, the overlay and the workflow.
3. Stopped before the first commit: `scripts/check_no_engine_imports.py` refuses the in-bench program under `evals/` (ADR-0080 point 3). The coordinator allowed the one new file in `apps/engine/change_engine/change_engine/tests/`, on the partner's words quoted by the line above ("the automatic bookkeeping test per company. New files only, plus one step in the checks").
4. Moved the program there, joined main at ac75ef892, ran the offline tests again.

## Files touched
- evals/harness/tenant_bench/: the port, the runner, the compose overlay
- apps/engine/change_engine/change_engine/tests/qa_018_bench_books.py: the program that runs in the bench (partner's lane, new file)
- evals/tests/test_tenant_bench.py: offline tests
- .github/workflows/tenant-acceptance-bench.yml: the CI job

## Decisions
- None by a founder. Open: what "per configured tenant" asks for (four sample companies on every engine change, as built, or a throwaway copy of each new customer's setup too).

## Tokens or cost
Unknown.

## Next step
QA-018: read the first bench run. The row stays `doing` until four companies match and three faults are caught by name.
