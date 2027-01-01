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

## Correction and fix round 1 (same day, after the review by Claude Sonnet 5.6)
- The line above, "Every guard of the port was removed once and a test failed", was wrong: the review found 8 of 44 removals that no test noticed, two of them real gaps. Both have a test now.
- The port also judges the state for edits, deletes, submits and cancels (from the plan; an edit where the plan says nothing only in the initial state), the records named in a field and the plan's revision. A wrong state answers `guard_failed`, which is not retryable. The audit record keeps the reason of a refusal.
- `services/operate/toolapi/authorize.py`: a call that names a file in an attachment field is refused until the check of the file's owner exists (Eldon by button, 2026-12-31; the partner's answer is open).
- `services/operate/README.md`: the full list of what the real record store owes.
- Port duty (b) is built on our side against a made-up store. It is met when a real store keeps that list on the bench.
- Guards again: 58 removals and changes, one at a time, in `engine_port.py`, `authorize.py` (the two new lines) and `calls.py`; a test failed each time, and the unchanged control passed. Six checks that others already covered were taken out.
- One more test after that: a role of one branch names only the records of that branch, also when the record moves before the write.
