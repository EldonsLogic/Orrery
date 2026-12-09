# Session log: qa-033-recheck-package-arg-bypasses

Date: 2026-12-06
Author: eldon
Tool and model: claude-code
Plan IDs: QA-033

## Summary
Independent re-check of #525 at 1bb9ff4d: all partner findings fixed or tracked; planted bypass probes found two literal engine loads the checker passed (a relative target resolved against a package given in another argument), now closed with tests first.

## Files touched
- `scripts/check_no_engine_imports.py`: `importlib.util.find_spec(name, package)` checks the package like `import_module`; an `__import__` with a level other than a literal 0 is dynamic (its package comes from the globals argument). Docstring: both rules, plus match-case, with and except captures and getattr equivalents (`operator.attrgetter`, `methodcaller`, `inspect.getattr_static`) under Not covered.
- `scripts/tests/test_check_no_engine_imports.py`: `PackageArgumentBypasses` (both tests failed before the fix).

## Decisions
- None.

## Checks
- `scripts/tests/test_check_no_engine_imports.py`: 92 passed; `check_no_engine_imports.py` OK on the real tree; `check_repo_hygiene.py` OK; `check_docs.py` 0 errors.

## Tokens or cost
Unknown.

## Next step
- The same two rules belong in the #523 base (QA-032), which has the same code; QA-035 split; QA-036 loader validation.
