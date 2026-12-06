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
Unknown or approximate, if known.

## Next step
Follow-up row to register the scorer in evals/gate/ if wanted; a real adapter run (QA-039 set notes the same).
