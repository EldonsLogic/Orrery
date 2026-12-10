# Session log: plt-036-ci-fix-468

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / fable-5.2
Plan IDs: PLT-036

## Summary
CI sweep: python-tests failed on #468 at 40ba4a8f in `contracts/tests/test_blueprint_modules.py::test_versions_agree`. The Blueprint schema went to 0.6.0 (typed `money`, ADR-0084) but `contracts/blueprint-modules.md` still said 0.5.0 and had no 0.6.0 changelog entry. Version line and changelog entry added; contracts tests 116 passed (1 failed before).

## Files touched
- contracts/blueprint-modules.md: Version 0.6.0 and changelog entry (modules unchanged)

## Decisions
- None.

## Tokens or cost
Not measured.

## Next step
PLT-036: partner review of #468 at the new head.
