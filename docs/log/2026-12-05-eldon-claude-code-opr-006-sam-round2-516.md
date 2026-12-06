# Session log: opr-006-sam-round2-516

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-006

## Summary
Sam's second-model review of #516 at 5233c0dd. Medium 1 fixed: every validation regex (`_AMOUNT`, `_PERIOD`, `_DAY`, `_DIM_VALUE` in the credit-note guard and the filter params) now uses `fullmatch`, so a trailing newline ("C1\n", "2026-11\n", "100.00\n") refuses instead of slipping past `$`. Low 2 fixed: `quantize` returns "0.00", never "-0.00". Lows 3 and 4 fixed in `docs/product/semantic-layer.md` (MET-006 list, full-match filters, unattributed invoices, order count ignores credit notes) and Q-670 (invoices must carry customer and branch). Low 5 (chat allow-list flag) stays a follow-up, needs both founders' agreement. main merged in. Operate tests: 848 passed, 1 skipped.

## Files touched
- services/operate/metrics/registry.py, services/operate/metrics/service.py, services/operate/tests/metrics/test_metrics.py, docs/product/semantic-layer.md, docs/open-questions.md

## Decisions
- None new.

## Tokens or cost
Unknown.

## Next step
Sam re-checks; both founders agree on deferring the chat allow-list flag; Eldon line-by-line if Tier 3 applies.
