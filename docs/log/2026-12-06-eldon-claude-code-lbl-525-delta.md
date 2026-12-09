# Session log: lbl-525-delta

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: QA-033

## Summary
Merged the #523 base (QA-032 security-tooling review fixes) into PR #525, kept both sides' rules, and closed two findings from the independent review of #525 with tests written first.

## Files touched
- scripts/check_no_engine_imports.py: merge resolution (package= judged before a dynamic name returns, now also for find_spec; __import__ level rule, fromlist targets and #523's literal-loader, marker, frame-guard and compile-shadow rules all kept; report() keeps the end line the EXEMPT pins need); find_spec on an importlib.machinery finder (PathFinder, FileFinder, BuiltinImporter, FrozenImporter, WindowsRegistryFinder) is a name API; a constant __import__ fromlist item naming a vendored copy (services.frappe) is forbidden; docstring updated.
- scripts/tests/test_check_no_engine_imports.py: MachineryFinderAndFromlist tests.

## Decisions
- None. Left open and listed in the docstring gap list: find_spec reached by getattr or through a finder instance held in a variable, and a variable fromlist item naming a vendored copy.

## Tokens or cost
Unknown.

## Next step
Re-review of PR #525 (QA-033) after #523 merges.
