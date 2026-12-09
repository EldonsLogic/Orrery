# Session log: lbl-523-delta

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: QA-032

## Summary
Closed the security-tooling review bypasses on PR #523 (engine import guard), each reproduced first with a failing test.

## Files touched
- scripts/check_no_engine_imports.py: a literal engine name or path anywhere in spec_from_file_location/spec_from_loader arguments is forbidden under the marker; the validated-loader marker never exempts package, globals, fromlist or a non-zero level, and a literal engine package is judged before a dynamic name returns; the marker reason must sit in the same comment token; the guard does not count in a function that mentions f_locals, _getframe, currentframe or locals; the compile shadow needs a direct module-level re/regex import with no other binding, and a 3-argument or mode= compile is still judged; bytes sources are decoded; pkgutil.get_data, pkgutil.walk_packages and importlib.abc are checked; docstring gap list extended.
- scripts/tests/test_check_no_engine_imports.py: tests for each finding and pins for the unpinned survivors.
- services/blueprint/adapter/harness.py: EngineLoaded (ValueError subclass, exported); make_harness re-checks after the factory.
- services/studio/engine.py: catches only EngineLoaded for the engine message, any other import failure maps to "cannot be imported"; Engine.new_harness checks before and after the factory.
- services/blueprint/tests/adapter/test_engine_guard.py, services/studio/tests/test_studio_security.py: factory not called when the pre-check fails, a factory that loads the engine is refused, other import errors map to EngineUnavailable.

## Decisions
- None. Bypasses left open are listed in the checker docstring gap list (methodcaller, container index, nullcontext, default-argument alias, mock.patch string targets, uncalled loader subclasses, a local refuse_engine_module).

## Tokens or cost
Unknown.

## Next step
Re-review of PR #523 (QA-032).
