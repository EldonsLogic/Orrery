# Session log: fix-523-fable-items-6-7

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-032

## Summary
Fixed the two blocking gaps an independent Fable read of Eldon's line-by-line delta found in the engine-import checker of #523, planted tests first (each form passed the checker before the fix).

## Files touched
- scripts/check_no_engine_imports.py: a builtin name (`__import__`, `exec`, `eval`, `compile`) that `funcs` or `attrs` bind to a different API is conflicted inside the alias pass (also an attribute write on any object, or a rebind in a function that is never called); a setattr-family call that stores a tracked API or module under a non-literal name, or with starred or keyword arguments, is dynamic; the conflict hit message says no marker exempts it; docstring: the new rule, the real settle limit, `getattr(builtins, 'setattr')` added to the gap list.
- scripts/tests/test_check_no_engine_imports.py: `test_builtin_name_rebound_to_another_api_is_conflicted`, `test_setattr_of_a_tracked_api_under_a_computed_name_is_dynamic`, `test_docstring_names_fable_read_gaps`, `test_alias_pass_limit_boundary`.

## Decisions
- None. Item 9 (unsettled file refused whole) stays as is.

## Tokens or cost
Unknown.

## Next step
Sam: re-check #523 at the new head, then formal Tier 3 approval.
