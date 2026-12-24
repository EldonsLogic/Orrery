# Session log: web-035-instagram-contract

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-035

## Summary
Messaging contract 0.3.0 opens Instagram: messages in, replies out within 24 hours, and a message its sender withdraws loses its words. Contract, sandbox connector, tests and a Proposed ADR. No real account, no call to Meta's API, made-up data.

## Sources
- A research note by Claude Sonnet 5.6 (outside the repo) was the start. Every fact this change builds on was read again on Meta's own seven pages on 2026-12-24; they are linked in section 13 of `contracts/connector-messaging.md`.
- What the pages do not state, or state in two ways, is listed as UNVERIFIED in ADR-0149 with how it is handled.

## Files touched
- `contracts/connector-messaging.{md,schema.json}` 0.2.0 to 0.3.0; examples (6 valid, 9 invalid; the "Instagram is blocked" example is gone); `contracts/events.md` 0.5.0 to 0.6.0 with its schemas; wording about Q-724 in the Blueprint contract.
- `connectors/messaging/messaging_connector/`: `withdrawal.py` (new), `webhook.py`, `durable.py`, `send.py`.
- Tests: `contracts/tests/test_messaging_instagram.py`, `connectors/messaging/tests/test_msg_instagram.py` (both new) and the lists that count rules, codes and examples.
- ADR-0149 (Proposed), Q-724 answered, Q-721 note, threat model section 4.11, residency map.

## Decisions
- [ADR-0149](../decisions/ADR-0149-messaging-0-3-0-instagram-and-withdrawn-messages.md), Proposed: 36 hours of retries, 60 hours age limit, 24 hours reply window, 1000 bytes and 999 characters, withdrawal rules.

## Checks
- Every messaging example on `main` gives the same verdict under the old and the new schema (19 valid, 127 invalid), so 0.3.0 only adds.
- `check_docs.py` 0 errors, `check_repo_hygiene.py` OK.
- The tests were written before the code. The local test queue was long, so the first run came after the code was in place; that each guard is held by a test is shown by taking the guard out (results in the next log entry of this file or in the PR).

## Tokens or cost
Unknown.

## Next step
WEB-035: the Instagram threads in the inbox screen (`web-035-instagram-threads`, stacked on this branch).
