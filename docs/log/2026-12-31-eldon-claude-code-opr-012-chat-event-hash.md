# Session log: opr-012-chat-event-hash

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-012,OPR-045

## Summary
The chat's message events now pass the event registry, and a refused event leaves a log line without its content. Found on the way in OPR-045 (PR 1053); the row that owns the chat's audit is OPR-012, and its status is unchanged.

## Which side was wrong
- `contracts/events.md` section 3 asks for `text_sha256` and `text_len` and does not state how the hash is written. The registry (`services/blueprint/events`, `data.agent.schema.json`) accepts 64 hex characters only.
- The registry's reading of today is taken, so the chat changed. It wrote `sha256:` in front of the hash. No contract or schema change.
- The chat's own message store keeps its prefix, because it recognises a repeated message by that value, also after saved state is restored.

## Refused before
- `chat.message_received` and `chat.message_sent` (`EVS-DATA-001`), on every turn. `chat.turn_completed` and `chat.rate_limited` were accepted.
- No host connects the chat to the real event store yet, so no real event was lost.

## What happens to a refused event
- Before: an error line with the event name and a traceback, and the traceback quoted the refused value.
- Now: one error line with the event name and the registry's code, for example `EVS-DATA-001`, and no content. The event is still not stored and the chat turn goes on.

## Files touched
- services/operate/chat/service.py: the hash in the two events, without the prefix.
- services/operate/runtime/memory.py: the log line of `StoreEventSink`.
- services/operate/tests/chat/test_chat_event_registry.py: new. Every event type the chat writes goes through the real registry check into the real in-memory store: all modes, long, empty and failed replies, a cancelled turn, message ids, a turn the change service answers, and the limiter's refusals. A check over the source fails when the chat gains an event type without a case.
- services/operate/tests/chat/test_chat.py: one assertion follows the new form.

## Checks
- Red first: 14 cases of the new file fail on the code before this change.
- Passed: the chat folder 124; Operate runtime (trace, audit id, loop, review fixes) and the event registry's schema and build tests; the demo's online answers; the agent behaviour evaluation 30.
- Own security read of the diff: it only removes content from a log.

## Not checked
- Only GitHub runs the full suites, PostgreSQL, Valkey and the real bench. The PostgreSQL event store was not run here.
- The limiter's reason `identity_missing` has no case: it needs a blank company or person, which no verified caller has.
- No second model has read this change.

## Seen, not changed
- `services/operate/agui/audit.py` also logs a failed write with a traceback, which can quote a refused value such as a run id. It is outside the chat.

## Decisions
- None beyond the reading above.

## Tokens or cost
Unknown.

## Next step
The second model's read of PR 1053 (OPR-045). OPR-012 stays open for its transcript and retention work.
