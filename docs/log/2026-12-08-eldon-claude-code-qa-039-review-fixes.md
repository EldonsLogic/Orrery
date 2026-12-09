# Session log: qa-039-review-fixes

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-039

## Summary
Fixed the three open findings from Sam's REQUEST_CHANGES on #548 (gpt-6.2-sol fix-check): strict echo is now part of the arabic_bidi scoring path, a test name no longer overclaims, and the IBAN row says echo only.

## Files touched
- evals/harness/scorers.py: `score_strict_echo`; `score_record(..., strict_echo=False)` adds it to answer records
- evals/harness/runner.py: optional per-set `scoring.json` (`load_scoring`, unknown keys rejected); report carries `strict_echo`
- evals/sets/arabic_bidi/scoring.json: new, `{"strict_echo": true}`
- evals/tests/test_arabic_bidi.py: shape-swap adapter negative control (runner fails it; passes with scoring.json removed), rename to `test_must_include_values_appear_in_input`, strict scorer asserted in the case and separator test
- evals/sets/arabic_bidi/README.md, evals/README.md: strict echo documented, "run by hand" removed, IBAN row "echo only, validity not tested"

## Decisions
- None. Opt-in per set, so other sets score as before.

## Tokens or cost
Unknown.

## Next step
Sam re-review of #548; native-speaker review of the set (QA-039 notes).
