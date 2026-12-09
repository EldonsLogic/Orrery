# Session log: fix-523-two-mediums

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: QA-032

## Summary
Fixed the two Mediums Sam's fix-check of #523 at ca19f698 left open (re-confirmed at 0b93787b), regression tests first (both failed before the fix).

## Files touched
- scripts/check_no_engine_imports.py: a name bound to a module in one table (mods, modattrs) and to a callable API in another (funcs, attrs, bare builtins) is conflicted inside the alias pass, so its alias copies inherit the conflict and no marker exempts a call through it; when the alias pass hits MAX_PASSES the whole file is reported unresolved (line 1) instead of scanning on with incomplete tables; an unsettled exec or compile source is dynamic.
- scripts/tests/test_check_no_engine_imports.py: `test_module_and_api_binding_is_a_conflict`, `test_alias_pass_limit_fails_the_file`.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Sam: fix-check and formal Tier 3 APPROVE on #523; #525 (QA-033) merges after it.
