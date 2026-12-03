# Session log: plt-026-round3-fixes

Date: 2026-12-03
Author: eldon
Tool and model: claude-code
Plan IDs: PLT-026,PLT-041,PLT-042

## Summary
PLT-026 round 3: partner decision implemented (over-cap alert only on an overrunning commit; cached fallbacks never stored, cache hits report the serving tier; rows PLT-041 and PLT-042 added).

## Files touched
- services/operate/runtime/model_call_fake.py, services/operate/tests/runtime/test_model_call_fake.py: two fixes, two tests written first
- contracts/model-call.md: 6.4 alert wording
- docs/PLAN.md: PLT-041 (redact), PLT-042 (ADR-0054 wording)

## Decisions
- Partner decision on PR 368 (2026-12-03): fix items 1 and 2, move redact and ADR wording to rows.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Verify-only check of the two fixes and rows by the partner side; PLT-041 and PLT-042 are todo.
