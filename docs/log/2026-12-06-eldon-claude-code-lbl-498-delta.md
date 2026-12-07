# Session log: lbl-498-delta

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: GOV-089

## Summary
Line-by-line delta review of #498 since 66245caa. Independent review found the anchor rollback let lock-free readers see the new kill state during the anchor write, and turned interrupts into FLG-050. Fixed: the anchor is now written before any state is applied (nothing to undo), only `Exception` becomes FLG-050; tests first; limits text corrected.

## Files touched
- services/control-plane/featureflags/store.py: anchor written first in commit and record_event.
- services/control-plane/tests/featureflags/test_flags_kill.py: interrupt propagates; reader sees nothing; once-key unburned; anchor-took-write limit.
- docs/security/money-kill-release.md: first limit bullet.

## Decisions
- None.

## Tokens or cost
Not measured.

## Next step
Partner re-review of #498.
