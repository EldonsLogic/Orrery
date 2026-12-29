# Session log: dsc-026-contract-limits-n1-round

Date: 2026-12-27
Author: eldon
Tool and model: claude-code / Claude Opus 5.6 (claude-opus-5-6)
Plan IDs: DSC-026

## Summary
PR #1051 takes in PR #1007 at `60fb3f9f8`, where the Medium N1 is fixed (a valid lift did not free an address if the event named no mail and its waiting row stood under a lost key). The merge had no conflict. No word of this pull request changed.

## Files touched
- None by hand, but this log.

## Checks
- The words that depend on N1 were read against the code, sentence by sentence: [connector-email.md](../../contracts/connector-email.md) section 5.2 and [ADR-0158](../decisions/ADR-0158-email-contract-0-2-0-limits-and-webhook-corrections.md) decision 10. "A valid lift of it frees the address, whatever version the event waited under" was wrong for an event without a message id and is true now; the code moved to the words. The other sentences on waiting events hold too.
- No threat model names waiting events: `docs/security/threat-model-messaging.md` leaves the email connector out, and the other two do not name it.
- The suites of the email connector, all contracts and the messaging connector: 3,877 passed.

## Decisions
- None.

## Left
- The contract does not say that an event with a time more than 300 seconds ahead ends no wait. The README of the connector does. No sentence of the contract is wrong without it.

## Tokens or cost
Unknown.

## Next step
The fix is read in PR #1007. DSC-026 stays `doing`.
