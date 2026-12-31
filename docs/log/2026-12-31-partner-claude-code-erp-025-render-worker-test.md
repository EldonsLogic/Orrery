# Session log: erp-025-render-worker-test

Date: 2026-12-31
Author: partner
Tool and model: claude-code / opus-5.6
Plan IDs: ERP-025

## Summary
The PDF worker's test helper `gone` failed when the process it looks at ended between opening `/proc/<pid>/status` and
reading it: Linux then answers the read with "No such process" (`ProcessLookupError`), and the helper only knew the
"no such file" of a process that had ended before. It made the required `python-tests` job red on #1212 at `5c171f17`
(run 52904022493, first attempt), which does not touch this code. Now both answers mean "gone".

A new test ends a real process at exactly that moment: red before the fix (`ProcessLookupError` at the same line as in the
job), green after it. The whole file: 32 passed, 2 skipped (they need WeasyPrint).

## Files touched
- `apps/engine/change_engine/change_engine/tests/test_erp_025_render_worker.py`: the helper and its test

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Nothing for this fix. ERP-025 goes on with the statements.
