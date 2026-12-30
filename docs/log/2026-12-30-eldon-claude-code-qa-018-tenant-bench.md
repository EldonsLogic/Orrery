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
5. Pushed (1 of 3) and opened #1200. The engine image scan is red there: it lists High CVEs in system packages of the pinned image with no fix listed. It is red on other branches the same evening, and this change does not touch the image.
6. Read the first bench run (https://github.com/EldonsLogic/Orrery/actions/runs/52837814261/job/163563496366, head 972a3b571, 1064 s). It is red, for one company:
   - `golden_sar`, `discount_sar` and `half_away_and_cancel` match the hand-worked figures.
   - All three faults are caught by name: `SI-1 Sales: engine [[0, 10]], expected [[0, 11]]`; `txn 3 (deliver DN-2): status posted, expected rejected`; `cancelled ledger row: SI-1 Sales`.
   - `kwd_three_decimals` differs on `SI-1`. By hand: receivables 16.625, sales 16.625. Engine: receivables 17.000, sales 16.625, Round Off 0.375 (credit). The invoice reads net 16.625, grand 16.625, rounded 17.000; the currency's smallest fraction is 0.
   - The other companies have the same setting. Their totals do not show it: 150.00 and 135.00 are whole, and 0.11 rounds to 0.00, where the engine posted the exact 0.11.
   - The hand-worked figure stays. The partner's open #1199 (CMP-046, ADR-0188 Proposed) sets the fraction to 0.001 for KWD at install, which should make this company match; not run together yet.

## Files touched
- evals/harness/tenant_bench/: the port, the runner, the compose overlay
- apps/engine/change_engine/change_engine/tests/qa_018_bench_books.py: the program that runs in the bench (partner's lane, new file)
- evals/tests/test_tenant_bench.py: offline tests
- .github/workflows/tenant-acceptance-bench.yml: the CI job

## Decisions
- Eldon, by button, 2026-12-30 (#950 comment 8234567846, posted by the coordinator): asked whether sample sales on four sample companies, each on its own fresh system and compared with hand-worked books, are enough to close QA-018, he answered "Yes, four sample companies (Recommended)". It is a click, not a read of the code. The row closes only when the four companies match on the real bench. A new customer's own setup is not tested by this row.

## Tokens or cost
Unknown.

## Next step
QA-018: after #1199 is merged, join main and run the bench again. The row stays `doing` until all four companies match in the same run that catches the three faults by name.
