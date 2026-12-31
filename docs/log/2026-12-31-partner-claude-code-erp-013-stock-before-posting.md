# Session log: erp-013-stock-before-posting

Date: 2026-12-31
Author: partner
Tool and model: claude-code; builder Claude Opus 5.5, reviewer to be Claude Sonnet 5.5 (same family, a different model)
Plan IDs: ERP-013

## Summary
Findings F1 and F2 of the ERP-013 bench job are closed in code. Before this change, the engine refused both inside
the submit and the owner saw `IMP-WRITE` with no row. Now the importer reads both in the books before any opening
document is made, and refuses with a row and a field:
- F1: stock the warehouse held before the opening gives `IMP-STOCK-HELD`.
- F2: a fraction on a whole-number unit gives `IMP-WHOLE-UNIT`.

Every stock line is now checked before the opening invoices are made, not after them. The live switch stays off.

## Files touched
- `apps/engine/change_engine/change_engine/importer/live_check.py`: `stock_held_before` and `whole_unit_fractions`
  (read only; they mirror the pinned engine's own checks, `stock_reconciliation.py:1097-1144` and `:95`,
  `transaction_base.py:452-517`).
- `apps/engine/change_engine/change_engine/importer/live_post.py`: the stock lines are prepared and checked before
  the invoices; the two new refusals.
- `apps/engine/change_engine/change_engine/importer/errors.py`: new `IMP-WHOLE-UNIT` (English and Arabic, Arabic
  unreviewed); `IMP-STOCK-HELD` also names an earlier movement.
- `apps/engine/change_engine/change_engine/importer/README.md`: F1, F2 and the order of the stock checks; the switch
  list's point 3 (ADR-0039 is Accepted) and point 4; the stale Q-303 and ADR-0039 sentences.
- `apps/engine/change_engine/change_engine/tests/test_erp_013_live_switch_on.py`: 15 new tests for F1 and F2 (in
  this file, which the tests workflow already runs).
- `apps/engine/change_engine/change_engine/tests/test_erp_013_live_adapter.py`: the stand-in engine refuses as the
  pinned engine does at insert, and answers the two new reads; one assertion follows the new order.
- `apps/engine/change_engine/change_engine/tests/test_erp_013_live_bench_switch_on.py`: bench tests 02 and 03
  assert the new answers.

## Checks
- Offline: the ERP-013 test files and the bench runner test: 1106 passed, 26 skipped (the bench classes skip
  offline).
- Mutations, each red: the date bound, the cancelled filter, the exact pair match in the query, each guard and the
  whole-number compare switched off. The exact pair match in the Python filter alone survives (the query is exact);
  both loosened together go red.
- The bench was not run in this session. The bench job (`erp-013-opening-import-bench`) must show tests 02 and 03 at
  the PR head. No new bench test was added, so the runner's minimum count stays 26.

## Decisions
- None. Open for the founders, not decided here: what a missing due date means, and the order of ERP-013, ERP-041
  and the switch.

## Tokens or cost
Unknown.

## Next step
ERP-013, in this order:
1. The operator log check on the headless entry and behind a proxy.
2. Due dates per opening invoice.
3. The entry point that takes company and person from the trusted session only.
4. The switch, as its own Tier 3 PR, last.
