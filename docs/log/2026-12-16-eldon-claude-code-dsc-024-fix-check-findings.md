# Session log: dsc-024-fix-check-findings

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-024

## Summary
Fixed the partner's round-2 fix-check findings on PR #739 (base d370bd74): N1 Medium (symbol-only opt-in keyword matched any symbol-only message), N2 Low (two guards without a test), N3 Low (unused `_dicts`, also Eldon's line-by-line item 33). N4 (PR body numbers): done with `gh pr edit` after 2990749b: test counts set to 199 (connector) and 1732 (contracts, messaging and email), plus one line summarising the review rounds.

## Files touched
- `connectors/messaging/messaging_connector/sanitise.py`: a keyword whose `keyword_form` is empty is never used, and an empty message form never matches an opt-in keyword (N1).
- `connectors/messaging/messaging_connector/webhook.py`: removed the uncalled `_dicts` helper (N3, item 33); `grep` found no caller.
- `connectors/messaging/tests/test_msg_refusals.py`: test for N1 (symbol-only, punctuation-only and format-character keywords).
- `connectors/messaging/tests/test_msg_rules.py`: two tests for N2 (a tainted envelope on a human-written send; send country taken from this channel's number, with the other channel's number listed first).

## Checks
- Connector tests: 199 passed. `contracts/tests`, messaging and email connector tests together: 1732 passed. Messaging contract tests (`contracts/tests/test_messaging_contracts.py`, `test_messaging_rules.py`): 297 passed.
- Mutation check: reverting the N1 fix fails 3 tests; removing `envelope.get("tainted") is True` fails the new taint test; comparing the send country with any of the contact's countries, or with the first-listed one, fails the new country test.
- N1 partly built: the reviewer also asked to refuse an empty-form keyword when it is set; no keyword setter exists yet (tests write `opt_in_keywords` directly), so that refusal is not built.
- Advisor (Opus) called once before handback.
- Not checked: CI on the new head; real provider behaviour.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
- DSC-024: the partner's fix-check of this commit; the security review by a different model and Eldon's line-by-line record should name the new head.
- Open, left as-is: `keyword_form` ignores emoji (Q-MT-9 interim rule), so the keyword "نعم 👍" also matches a plain "نعم" message (reviewer note under N1).
- When a keyword setter is built: refuse a keyword whose form is empty (N1).

## Follow-up: two consent gaps asked by the coordinator (no code change)
- STOP with a malformed timestamp (`webhook.py:292-295`): not built. Recording it conflicts with `contracts/connector-messaging.md`: line 79 (a timestamp off the connector's format is dropped, alerted and audited; `providerSentAt` derives only after the check), line 16 (`providerSentAt` and `providerTimestampRaw` required on Meta channels) and line 62 (a WhatsApp or Messenger STOP copies a real time, a null is refused, no time is invented). Connector tests `test_timestamp_format_fails_closed` and `test_bad_whatsapp_timestamp_is_dropped` assert today's drop. Needs a contract decision (ADR and security review), outside `connectors/messaging/`.
- STOP as a WhatsApp quick-reply button (`webhook.py:110-114`): not built. The contract has no button, interactive or quick-reply inbound shape, and v1 `inboundContent` is `["text"]` (line 12), so a button STOP arrives as `unsupported` and revokes nothing. Already listed in the README under "Not built yet". Needs a contract change first.
- Advisor (Opus) consulted on both before deciding.

## Follow-up 2: contract 0.2.0 for both STOP gaps (Eldon: "Change contract now", 2026-12-16)
- Decision: [ADR-0123](../decisions/ADR-0123-messaging-0-2-0-stop-without-provider-time-and-button-replies.md) (Proposed). connector-messaging goes from 0.1.0 to 0.2.0: an opt-out with a missing or malformed provider time is recorded with a null time and `providerTimeRejected`, still alerted and audited; WhatsApp button and list replies become `content.type: button_reply`, scanned for opt-out on the label and the payload, and never grant; Messenger postbacks are held. Rules 18, 27, 30 and 37 were amended in place.
- Files: `contracts/connector-messaging.md`, `contracts/connector-messaging.schema.json`, `contracts/README.md`, `contracts/tests/test_messaging_rules.py`, `docs/decisions/ADR-0123-*`, `docs/decisions/INDEX.md`, `connectors/messaging/` (`webhook.py`, `consent.py`, `contract.py`, `__init__.py`, README, tests).
- Lanes: `contracts/` and `connectors/` are Eldon's lane; `docs/decisions/` is shared and needs the partner's review.
- Tests first: the `test_v020_*` contract and connector cases failed before the change. Afterwards, `contracts/tests` and the connector tests: 1547 passed. `check_contracts.py`, `check_docs.py` and `check_repo_hygiene.py` passed.
- Sources: Meta webhook references for button, interactive, messages and messaging_postbacks (accessed 2026-12-16; URLs in the contract, section 8, and in the ADR).
- The partner's APPROVE at d370bd74 no longer covers the head: the contract and a shared path changed.
- Security review (RULES 42) by Sonnet 5.5 of d370bd74..5ae5d925, which also covers d370bd74's STOP-lift logic; it judged that logic sound. Blocker 0, High 0. Fixed with tests:
  - M1: a button with no label now still revokes.
  - M2: a Messenger quick-reply payload is now scanned for opt-out.
  - L3: payload flags are kept.
  - L5: rule 30 now checks the source's messageId.
  - L4 (over-revoke from business ids) is recorded in ADR-0123.
- Still open (Low): `first_receipt_for` is not keyed by tenant; a well-formed but impossible provider time counts as real; provider clock skew of up to 300 s around a STOP lift.
- After the fixes, `contracts/tests` and the connector tests: 1552 passed.
