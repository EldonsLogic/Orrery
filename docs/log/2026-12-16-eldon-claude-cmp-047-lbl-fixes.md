# Session log: cmp-047-lbl-fixes

Date: 2026-12-16
Author: eldon
Tool and model: claude (Opus, worker subagent)
Plan IDs: CMP-047

## Summary
Fixed Eldon's line-by-line items 6 and 12 on PR #744: upgrade and roll-back refuse a pin whose source is not `store` (`pin_not_store`, permanent), and `raise_floor` is founder-only (a service actor is refused `actor_not_allowed`, nothing written). Tests first; control-plane suite 1413 passed.

## Files touched
- services/control-plane/packupgrade/pinregistry.py: `_state` store-source check; `raise_floor` staff-only check.
- services/control-plane/packupgrade/README.md: both rules documented.
- services/control-plane/tests/packupgrade/test_pinregistry.py: `raise_floor` calls use the founder actor; two new tests.

## Decisions
- None beyond the recorded line-by-line answers (items 6 and 12, option B).

## Tokens or cost
Unknown.

## Next step
CMP-047: remaining open items listed in services/control-plane/packupgrade/README.md.
