# Session log: fix-527-rollback-batch

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: CMP-059

## Summary
Fixed the Lows of Sam's review of #527 at 10719503 in the same PR (RULES 53): the roll-back batch no longer lets an unresolved tenant block a confirmed one, ADR-0093 says CMP-059 is folded into #527 with its continuation in CMP-054, and the CMP-047 row carries the `fromVersion` compare-and-set (or forward request-id query) and its race test.

## Files touched
- services/control-plane/packupgrade/scheduler.py: `_roll_back_step` orders confirmed tenants first; a tenant that only holds uses no batch slot.
- services/control-plane/tests/packupgrade/test_packupgrade_rollback_batch.py: two batch=1 tests (both fail on the old code).
- services/control-plane/packupgrade/README.md: roll-back batch order.
- docs/decisions/ADR-0093-tenant-upgrade-scheduling.md (Proposed): introduction and section 2.1 wording on CMP-059 and CMP-054; section 6 batch order.
- docs/PLAN.md: CMP-047 row requirement for the late forward landing residual.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Sam's formal re-review of #527; Eldon's line-by-line of the delta (Tier 3); #527 waits for #520 (CMP-053) to land or a retarget.
