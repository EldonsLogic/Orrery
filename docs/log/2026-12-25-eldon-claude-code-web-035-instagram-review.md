# Session log: web-035-instagram-review

Date: 2026-12-25
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-035

## Summary
The partner's side reviewed #1006 at 77d79968 (4 Medium, 10 Low, RULES 42 passed). This session closes the points in one push. The contract stays 0.3.0, because it is not on `main` yet. Sandbox and made-up data only, no call to Meta.

## What changed
- **M1, one message, one record.** The cause was in the intake: when a step failed after the record was written, the provider's repeat made a second record. Now the repeat takes up the first one, on every channel, so the deletion names the message that was handed on. `message.withdrawn` carries `provider_message_id`.
- **M2, the mark.** It names nobody (one hash of account, message id and sender) and is removed with the dedup keys (193 hours or more) by `Connector.purge`. ADR-0149 says why it is not tied to the contact: the mark holds no contact, and no code deletes contacts yet.
- **M3, the kept hash.** A keyed hash needs a stored secret for each company that lives as long as the consent evidence, and changes rule 42 for every channel; it is not in this PR. The contract, ADR-0149 and MT-71 say plainly that the hash has no key, is equal in every company and can be guessed. MT-71 goes from L to H. The validator refuses a production Instagram account until Q-MT-17 and Q-MT-18 are closed.
- **M4, what a withdrawal reaches.** Section 13 names the one store that loses the words. The deletion is handed on again when it comes again, and `Connector.is_withdrawn` answers for whoever holds a copy.
- **L1 to L4, L6 to L8, L10** fixed: the mark is written before anything can fail; only the JSON value `true` counts; only the writer withdraws; the audit line has the provider's id; the threat model says what `built` means; the length limit holds for approved texts; a list body counts for Instagram only; a deletion of our own message leaves no mark.

## Left open, and where
- L5: the WEB-035 row says in #1017 that the contract part was Tier 3.
- L8, second half: Messenger's own echo mark, Q-MT-21 and MT-68.
- L9: the unit of Meta's time stamp, UNVERIFIED table of ADR-0149.
- Whether a deletion's `sender.id` is the writer is UNVERIFIED, same table.
- Nothing calls `purge` on a schedule yet; that belongs to the host of the real connector (DSC-034).

## Decisions
- [ADR-0149](../decisions/ADR-0149-messaging-0-3-0-instagram-and-withdrawn-messages.md), still Proposed: decision 5 and the alternatives.

## Checks
- New cases against the code of 77d79968: 41 red, 39 green in `test_msg_withdrawal.py` and `test_messaging_instagram.py`; 6 red in the event tests. The green ones hold behaviour that was already right. Some red ones are red because `purge` and `is_withdrawn` did not exist.
- With the new code: 857 messaging, contract and event tests pass locally.
- 23 one-line breakages of the new rules in a copy, one at a time: 22 turned a test red at once. The tenant check of a record that is taken up again was held by nothing; it has its own test now and turns red.
- One test of the round before is replaced: it held that a mark outlives the purge, which is what M2 changes.
- `check_docs.py` 0 errors, `check_repo_hygiene.py` OK.

## Tokens or cost
Unknown.

## Next step
#1017 takes this head in. The partner's side reads the difference from 77d79968.
