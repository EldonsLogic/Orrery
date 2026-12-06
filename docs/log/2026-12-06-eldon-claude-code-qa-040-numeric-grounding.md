# Session log: qa-040-numeric-grounding

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-040

## Summary
QA-040: numeric grounding scorer, 40 Arabic and English cases, 64 tests. An Opus advisor found 7 real gaps (glued currency codes, identifier and date parts grounding figures, dropped minus, impossible dates, suffixes, nbsp separators); all fixed with tests.

## Files touched
- evals/harness/numeric_grounding.py: scorer and runner
- evals/sets/numeric_grounding/cases.jsonl: 40 cases
- evals/tests/test_numeric_grounding.py: tests
- docs/PLAN.md: QA-040 row doing

## Decisions
- None. Known limits are in the scorer docstring (d/m/y slash dates, year-less dates match any year, no spelled numbers). Not registered in evals/gate/; a follow-up row does that.

## Tokens or cost
Not measured (small fix session).

## Next step
Follow-up row to register the scorer in evals/gate/ if wanted; a real adapter run (QA-039 set notes the same).

## Follow-up fix (review of 81253f61)
Renamed the cases file to `cases.ndjson` so the shared harness check (which loads every `*.jsonl` under `evals/sets/`) skips it; updated the default path in `load_cases` and the tests. Filled the cost line. The optional bare `m` suffix note is left as documented conservative behaviour.
