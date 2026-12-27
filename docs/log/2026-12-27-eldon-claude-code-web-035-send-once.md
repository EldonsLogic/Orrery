# Session log: web-035-send-once

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-035

## Summary
The partner's side read #1006 at 9e660174 and left one Medium: a second send with the same idempotency key, arriving while the first reads its token, was sent again. It is closed here, with the open Lows that are real. `main` is merged in. Sandbox and made-up data only.

## What changed
- **M1, one key is sent at most once.** The key is claimed in the durable store, by tenant, before the token is read. The provider's message id and the end of the claim are one transaction. The key is freed only when nothing can have been sent. An unknown outcome keeps it for good, also after a restart (contract section 3, MT-52). After an unclear answer a repeat now gets `outcome_unknown`; it got `request_in_progress` before.
- **The daily count** is read again when it is raised, so a send inside another one is no longer lost from it.
- **Two first deliveries of one STOP at once** end in one contact and one record, and the deletion names it (partner 4a).
- **An empty `is_echo`, `is_self` or `is_deleted`** counts as none, so a STOP beside it counts (partner 4b).
- **Words:** the purge after 193 hours has no timer yet (contract section 13, data residency map). Q-MT-17 and Q-MT-18 stand in `docs/open-questions.md` as Q-1009 and Q-1010, owned by both founders (partner 4c, 4d).
- The account part of the withdrawal mark has its own test (L4).

## Left open, and why
- L1, a Messenger deletion mark is not read: Messenger gets its own pass (Q-MT-21, MT-68).
- L3, a refused deletion leaves its mark: the mark names its sender, so it reaches nobody else's message, and it has to be written before the lookup.
- L5, `is_withdrawn` answers MSG-014 or `unknown_ref`: the same two codes as every tenant lookup in the connector.
- 4e, an SMS provider that uses an id again with the same words after the purge gets the old record: how SMS providers use ids is not known before a provider is chosen (DSC-034).
- 4f, a deletion that Meta signs with another sender before the message arrives writes an audit line with no message id: `sender.id` of a deletion is in the UNVERIFIED table of ADR-0149.
- A claim left by a stopped process raises no alert by itself (MT-52, DSC-034).

## Decisions
- None beyond ADR-0149, still Proposed. The contract stays 0.3.0, because it is not on `main` yet.

## Checks
- New send tests against the old code: 14 red, 3 green. New STOP tests against the old code: 5 red.
- With the new code: connector and contract tests pass, and the 206 event tests.
- 16 one-line breakages of the new rules in a copy, one at a time: 15 turned a test red at once. The second look-up of the contact was held by nothing; its test now uses a person who never wrote before, and turns red.
- One older test changed: after a store that failed following the send, a repeat is `outcome_unknown`.
- `check_docs.py`, `check_repo_hygiene.py`, `check_plan_independence.py`, `check_contracts.py` and `check_off_until_checked.py` pass.

## Tokens or cost
Unknown.

## Next step
A model line that took no part in the change reads it from the merge commit on. #1017 takes this head in.
