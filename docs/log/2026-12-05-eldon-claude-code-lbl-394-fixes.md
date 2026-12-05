# Session log: lbl-394-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-022

## Summary
Applied the fixes from Eldon's Tier 3 line-by-line review of PR #394 (items 5, 7, 9, 10, 11, 12, 16, 20, 23, 25, 35, 38, 43, 49; 7, 10, 11, 12, 23 and 43 from an independent review of the 13 Risky items by a different model), each with a test written first and seen failing; merged the updated base branch `dsc-021-payments-connector` (#393 line-by-line fixes) into the head first. 480 contract tests and 118 event tests pass.

## Files touched
- `contracts/connector-messaging.schema.json`: the inbound message has one receive time, `webhook.receivedAt` (top-level `receivedAt` removed; items 5 and 20).
- `contracts/examples/connector-messaging-inbound-*.json` and `contracts/examples/invalid/connector-messaging-inbound-*.json` (20 files): top-level `receivedAt` removed.
- `contracts/examples/connector-messaging-send-marketing-template.json`: `tainted: true` (its contact has an inbound thread on the same channel account), `payloadHash` and `batch.manifestHash` recomputed (item 49).
- `contracts/connector-messaging.schema.json` and `.md` (consent): a keyword STOP is stale only against the contact's own later opt-in, never a tenant-recorded grant (item 10); `capturedBy` is platform-set from the capture path and only a keyword opt-in may lift a contact STOP, `web_form` removed from that branch (item 23); a Messenger keyword opt-in with no verified number country is refused (item 10).
- Same files: validator rules for MSG-002, MSG-010, MSG-011 (item 11); taint also follows a tainted drafting turn (item 7); a signed SMS webhook must carry a signed or payload time, and the age limit covers delivery statuses (item 12).
- `contracts/examples/invalid/connector-messaging-regrant-by-web-form-after-stop.json`, `connector-messaging-capability-sms-signature-no-time.json`: new negative fixtures, pinned in `EXPECTED`; `chain_refusal` follows the item 10 rule.
- `docs/security/action-policy-table.md`: AP-MSG-03 approver with step-up, AP-MSG-04 not agent-draftable, the interim exception names prompt-injection-defence 4.5 (item 43).
- `services/blueprint/events/schemas/data.message.schema.json`: `opt_in_keyword` added to the `message.received` flags (item 25).
- `contracts/tests/test_messaging_rules.py`: `consent_refusal` picks the latest record by parsed instant (item 35); new tests for items 5, 16, 35, 38 and 49.
- `services/blueprint/tests/events/test_ev_schemas.py`: event flags equal the contract's inbound flags; an opt-in event validates.
- `docs/decisions/ADR-0078-messaging-and-sms-connector.md` item 4: at most one auto-reply per conversation per service window (items 9 and 38; ADR still Proposed).
- `docs/PLAN.md` DSC-024: acceptance line, every `x-validator-rules` entry and every MSG-001 to MSG-016 refusal implemented and tested against both test files (item 16).
- Advisor pass (Opus): stale-STOP wording aligned in the schema (`providerSentAt` description, undated-STOP and dedup rules), contract sections 5 and 6 and ADR-0078 item 8 ("cannot end the contact's own later opt-in"); `capturedBy: contact` only through a bound keyword message in 0.1.0; the reference `GRANT` is now tenant-captured (`in_person`) and the contact opt-in cases use keyword grants; the Messenger side effect (a STOP there cannot be lifted in v1) is stated in section 6 and asked as Q-797 in `docs/open-questions.md`.
- Merge of `dsc-021-payments-connector`: conflicts in `docs/PLAN.md`, `docs/open-questions.md` and `test_ev_schemas.py` resolved by keeping both sides.

## Decisions
- The `$`-ended patterns in event data schemas (trailing newline) are left for one change across all event schemas (item 25 option A).
- Production hold stays a validator rule plus a required `legalClearanceRef` (item 18, founder decision of 2026-11-27).

## Tokens or cost
Unknown.

## Open
- `contracts/tests/test_payments_contract.py::test_ref_accepts_random_uuids_and_ulids` (from #393) failed once on a random ULID with a long digit run; it passed on three reruns. Flaky, belongs to DSC-021.

- Residual, fails safe: staleness compares with the head record only, so after STOP, the contact's opt-in, then a tenant revoke and grant, a replay of the first STOP re-locks the contact. Comparing with the latest contact grant in the chain is left to DSC-024.
- The payments ULID test failed a second time in this session; DSC-021 should make it deterministic.

## Next step
Partner re-review of #394 at the new head; ADR-0078 acceptance; DSC-024 builds every validator rule.
