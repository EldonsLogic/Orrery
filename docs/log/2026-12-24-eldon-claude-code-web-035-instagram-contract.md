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
- The test suites ran on GitHub (PR #1006), because the local queue was long. First run: the new test file was not listed in `tests.yml`, now it is. Second run: `message.withdrawn` was missing in one list of event types in a test, fixed.
- The tests were written before the code, but they first ran with the code in place, so a first red run was not seen. Instead each new guard was taken out of a copy of the tree, one at a time (local run): 31 of 35 turned a test red at once. Nothing held the other four (a delivery notice on Instagram, the button payload, another tenant's record, a STOP as the last standing message); each has its own test now and turns red.

## Review round (Claude Sonnet 5.6 at 3ecc354c: 1 Medium, 3 Low, RULES 42 passed)
- Medium: a withdrawal was marked as seen before its audit line and hand-off, so one failure lost it for good. It is marked last now. One test fails each of the seven steps once and expects the repeat to finish, another checks the order. Run locally against the old code first: red for the alert, for both audit lines and for the order (and for the new look-up, which the old code did not have); the steps before them already held.
- Low: `events.md` says what happens when the withdrawal comes first; the STOP time rule in section 6 names all Meta channels; section 13 covers quick replies, story replies and links to media. Both Meta pages were read again on 2026-12-24: neither states how long such links work.

## Tokens or cost
Unknown.

## Next step
WEB-035: the Instagram threads in the inbox screen (`web-035-instagram-threads`, stacked on this branch).
