# Session log: qa-032-sam-review4-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / claude-opus-5-5
Plan IDs: QA-032

## Summary
Fixed the partner's fourth review of #523: the blueprint loader checks for the engine between the factory lookup and the call, and the checker parses constant bytes exec/eval/compile sources as Python does, so a coding declaration is honoured.

## Files touched
- services/blueprint/adapter/harness.py: resolve the factory, refuse a loaded engine, then call it.
- services/blueprint/tests/adapter/test_engine_guard.py: a lazy module `__getattr__` that loads the engine never reaches the factory.
- scripts/check_no_engine_imports.py: bytes sources go to the parser unchanged; bytes and str never mix; bytes loader paths decoded before the path check.
- scripts/tests/test_check_no_engine_imports.py: latin-1 bytes sources, bytes concatenation, mixed and f-string cases.
- Delegated: one independent advisor read of the diff (read-only); result recorded in the PR comment.

## Decisions
- None new; follows the 2026-12-05 fail-closed rule for exec/eval.

## Tokens or cost
Unknown.

## Next step
Partner re-review of #523; Eldon's line-by-line for QA-032 (Tier 3). Review size note (Low 3) stands: follow-ups go in their own PRs.
