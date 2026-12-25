# Session log: cmp-047-pin-event

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: CMP-047

## Summary
Builds the last missing sentences of row CMP-047, on top of #1050: the registered event of a pin change with its urgent mark, `rollback_pin` through the emergency path, and the read that the pack loader needs.

## What was built
- `country_pack.pin_changed` is a closed type in the event contract (events.md 0.7.0) and in the event library. Two marks: `urgent` (the version was published as an urgent change, read from its publish record) and `emergency` (a roll-back without a schedule).
- `rollback_pin` of `packpublish` asks `EmergencyRollback` and writes no pin itself. The publisher's store has no call for pins any more.
- `packupgrade/pinsource.py`: site class, pin, `minIndexSeq`, `indexDigest` and cohort for the loader, read only. country-pack-store.md 0.5.2 says when the floor may be empty (text only).
- ADR-0166 (Proposed) records the choices.

## Decisions inside the task
- Urgent version and emergency roll-back are two fields, because they are two facts.
- Without a readable publish record of exactly this version no pin moves, an emergency roll-back included. The pack files come from the same store.
- events.md takes 0.7.0, because 0.6.0 belongs to the open PR #1006.

## Open
- Only the partner's answer to Q-971 and to Q-972 keeps the row open. The code refuses both cases until then.
- CMP-054: the real stores, the outbox, and who raises `minIndexSeq` after each new index. CMP-044: the loader calls `PinSource`.

## Tokens or cost
Unknown.

## Next step
CMP-047: the partner's answers to Q-971 and Q-972; ADR-0152 lists what to change on that day. Then CMP-054.
