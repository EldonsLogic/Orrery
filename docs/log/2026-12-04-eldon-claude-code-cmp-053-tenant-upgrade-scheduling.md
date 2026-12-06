# Session log: cmp-053-tenant-upgrade-scheduling

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: CMP-053

## Summary
Built tenant upgrade scheduling for country pack versions (CMP-053) in `services/control-plane/packupgrade/`: cohort windows (canary then general), hold, release and roll-back, every step audited first and fail closed, ports with fakes. Stacks on #489.

## Files touched
- services/control-plane/packupgrade/: new package (scheduler, ports, fakes, errors, README).
- services/control-plane/tests/packupgrade/: 44 tests; hold and roll-back audit tests written first and seen failing.
- docs/PLAN.md: CMP-053 row set done with a note.

## Decisions
- Pins move only through a `PinMover` port (the CMP-047 `check_upgrade` caller); this package never writes pins, registry rows or the floor.
- Upgrade pins carry the pin schema's `accountantBoundary` approval; roll-backs carry `founderRollback` (Q-655, Q-657).
- Per-tenant intent written with compare-and-set before each move (from an independent Sonnet review: untracked moves on lost commits and a hold racing an advance).

## Delegation
- Sonnet subagent, read-only review of packupgrade/: 10 findings; fixed 1 to 6 and 10 (intent-first, stable mover ids, unknown outcomes rolled back, replay before time checks, expected version on roll-back); 7 to 9 documented as open in the package README.

## Tokens or cost
Unknown.

## Next step
CMP-047 implements the real registry rows and `PinMover`; CMP-054 the real `AuditStore` (same-id writes must be retries). Founder question: should every schedule require a canary cohort?
