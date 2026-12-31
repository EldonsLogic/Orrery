# Session log: opr-004-engine-port

Date: 2026-12-31
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: OPR-004

## Summary
First slice of the open parts of OPR-004: the engine port for writes to one stored record, with port duty (b) and the caller's scope and version, over a record store that is still to be built on the engine side.

## Files touched
- `services/operate/toolapi/engine_port.py` (new): looks at the record, judges scope, version and state, and hands the write over with what it saw.
- `services/operate/toolapi/calls.py`: a refusal of the port now reaches the caller as `not_found` or `conflict` (contract section 7); before, every one was `engine_error`.
- `services/operate/toolapi/i18n/refusals.json`: a sentence for a changed record in English and Arabic (Arabic unreviewed, as the file says).
- `services/operate/tests/toolapi/test_engine_port.py`, `live_records.py` (new): tests and a made-up record store.
- `services/operate/README.md`: how the port works and what is not built.

## Tests
Local, Python 3.12: `services/operate/tests/toolapi` 2337 passed; `tests/agentdefs`, `tests/runtime/test_redact.py` and `services/studio/tests/test_practice_plan_tools.py` 774 passed. Every guard of the port was removed once and a test failed. The one-transaction promise is tested against a made-up store only.

## Decisions
- None. Where a person's record reads and writes live on the engine side is Q-796, open for both founders.

## Tokens or cost
Unknown.

## Next step
OPR-004 stays `doing`. Next without an answer: duty (d), then the plan loader with the flag, then the chat's tool port. Nothing here is switched on: no real record store exists.
