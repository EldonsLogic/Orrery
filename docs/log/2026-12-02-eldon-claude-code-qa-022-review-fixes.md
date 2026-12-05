# Session log: qa-022-review-fixes

Date: 2026-12-02
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-022

## Summary
Fixed the partner's review of PR #413: the engine-import check now resolves importlib and builtins bindings, evaluates constant targets, fails closed on unresolved dynamic targets (marker exemption), and parses bytes.

## Files touched
- scripts/check_no_engine_imports.py: binding resolution, constant evaluation, dynamic fail-closed, bytes parsing, docstring coverage notes
- scripts/tests/test_check_no_engine_imports.py: planted regressions first (aliases, name=, package=, constants, false positives, BOM, latin-1, syntax error line, invalid UTF-8)
- services/studio/engine.py: comment-only validated-loader marker on the configured module:factory loader
- services/blueprint/adapter/harness.py: comment-only validated-loader marker on the operator-set ADAPTER_HARNESS loader (added by the orchestrator, Opus 5.5)

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Add the validated-loader marker to services/blueprint/adapter/harness.py:139, then push and re-request review (QA-022).
