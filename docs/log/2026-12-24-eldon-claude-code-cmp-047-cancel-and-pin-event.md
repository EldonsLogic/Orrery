# Session log: cmp-047-cancel-and-pin-event

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Parts (c) and (d) of what README listed as open for CMP-047, on top of `cmp-047-pins-and-live-checks`. When the answer to a forward move is lost, the registry now settles that request for good, so a roll-back can finish and the market is free again. Each pin change writes the company's own `country_pack.pin_changed` event with the pin.

## Files touched
- services/control-plane/packupgrade/pinregistry.py: `cancel_upgrade`, `request_cancelled`, the event in the pin's own write.
- services/control-plane/packupgrade/scheduler.py: a roll-back asks the registry about every unconfirmed forward move; new end state `cancelled` for a company that never moved; Low findings 2, 4, 5 and 6 of the #843 review.
- services/control-plane/packupgrade/ports.py, fakes.py, README.md (also the Low findings of the #930 review).
- services/control-plane/tests/packupgrade: test_cancel_forward.py (new), test_pinstore_contract.py, and the older tests on unknown outcomes.
- docs/decisions/ADR-0093-tenant-upgrade-scheduling.md (Proposed): the registry's answer and the end state `cancelled` in section 6.

## Decisions
- None new. ADR-0093 section 6 already asked CMP-047 for a query or a cancel; a cancel was built, because a query alone does not stop a late call.
- The event type is not registered in `contracts/events.md` or the event schemas here: #1006 changes both files. It follows after that merge.

## Tokens or cost
Unknown.

## Next step
CMP-047: register `country_pack.pin_changed` after #1006, then build Q-947 and Q-948.
