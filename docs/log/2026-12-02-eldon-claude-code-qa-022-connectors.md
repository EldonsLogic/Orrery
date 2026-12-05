# Session log: qa-022-connectors

Date: 2026-12-02
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: QA-022

## Summary
The engine-import check now scans `connectors/` as well as `services/`, matching ADR-0080 point 3 in the partner's wording ("`services/` and anything outside the engine process").

## Files touched
- scripts/check_no_engine_imports.py: scans `services/` and `connectors/`.
- scripts/tests/test_check_no_engine_imports.py: connectors are scanned; other trees are not.
- docs/PLAN.md: merged the revised GOV-079 base; QA-022 text.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
- QA-026 licence allow-list check (its own PR).
