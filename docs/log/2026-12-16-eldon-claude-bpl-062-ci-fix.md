# Session log: bpl-062-ci-fix

Date: 2026-12-16
Author: eldon
Tool and model: claude
Plan IDs: BPL-062

## Summary
python-tests failed on 5 evals/tests/test_e2e_rehearsal.py tests (BS-015 at go-live): the rehearsal's production compile used the interview-template mapping with the golden-path cost_price/selling_price rigid targets, which production now refuses. The test input now uses cmp.resolve_golden_item (moves both to unmapped); the rule is unchanged.

## Files touched
- evals/tests/test_e2e_rehearsal.py: production mapping resolved via cmp.resolve_golden_item

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Re-run CI on BPL-062. engine-image-vulnerabilities failure is separate and untouched.
