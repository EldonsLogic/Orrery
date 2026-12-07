# Session log: qa-040-attribution

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-040

## Summary
Fixed the partner's two open Mediums on PR #551: explicit currency amounts now scale the same way in every form, and the scorer checks that each figure's record, measure, unit and source agree with a grounded copy.

## Files touched
- evals/harness/numeric_grounding.py: ISO codes in any case and any currency sign mark an amount; glued codes (CAD2m) read; bn, mn and billion multiply; other scale words in an amount are flagged as `unsupported_scale`; grounding keeps source, record, measure and unit per figure; answers that attach a figure to the wrong one report it as `misattributed`.
- evals/tests/test_numeric_grounding.py: tests written first for the currency forms, unsupported scales and negative controls (swapped records, swapped measures, wrong unit, wrong source, wrong date record).

## Decisions
- Field names constrain a figure only when written as the field name; Arabic wording and synonyms do not (documented in the scorer).

## Tokens or cost
Unknown.

## Next step
Partner fix-check of #551.
