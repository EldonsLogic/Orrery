# Session log: dsc-026-unrecorded-send-fix

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-026

## Summary
PR #737: a hard bounce, complaint or unsubscribe for a send whose send record failed to save is no longer dropped. The pre-send recipient claim now holds the keyed address hash and is matched instead; anything unmatched is a platform-level row with an alert. Provider body field names were checked against the official docs.

## Files touched
- connectors/email/email_connector/gate.py: the recipient claim written before each provider call holds the send record's fields (address hash included) and is bound to the message id after the record is written; `message_key` drops one pair of angle brackets.
- connectors/email/email_connector/webhook.py: `_unrecorded_send` (claim match by address hash; shared address suppressed with contactRef null and alerted; no match gives an `unmatched_email_events` row and an EML-002 alert); Postmark record `ID` dedup, null `MessageID` on SubscriptionChange; doc URLs.
- connectors/email/email_connector/memory_store.py: per-table failure toggle, `items`, `unmatched_email_events`.
- connectors/email/tests/test_webhooks.py: 25 new tests (184 pass).
- connectors/email/README.md: behaviour and remaining UNVERIFIED items.

## Decisions
- Design (advisor-checked): the body address is used only as a lookup key into our own pre-send claim, so the recipient and contactRef still come from our record (contract 5 rule 2). No match means no suppression, plus a platform row and an alert; the tenant comes from the endpoint, but the contract forbids taking the recipient from the body.
- Delivered, open, click and soft bounce for an unknown id keep the plain EML-002 audit.

## Review
- Sonnet security review of 3aa7142e: no High. Fixed: M1 (an unsigned Postmark body could match any unbound claim: claims now carry `claimedAt`, match only within maxEventAgeHours and not after the event, and an event with no message id or time is alert-only), M2 (Postmark `ID` alone as event id let a forged ID pre-empt the real bounce: id now message id + record type + ID), L4 (claims ordered by `claimedAt`; ambiguous case suppresses each matched hash), L5 (a far-future event is no longer retried forever), L6 (claim build refuses cleanly). Documented, not changed: L3 (bound claim plus an id-format mismatch gives the alert only), L7 (real store needs an index), M1 residual (a Postmark credential holder can hit an unbound claim inside the window). 184 tests pass.

## Tokens or cost
Unknown.

## Next step
DSC-026: index for the claim lookup in the real store; confirm SendGrid `sg_message_id` cut and Mailgun send-id brackets against a live test send; real SNS/SendGrid verifiers.

## Round 1 (sayegh9 review at 78801798): fixes
- H1, L2, L3 (5d094c44): 1 MiB cap with an audited 413; nested JSON and missing webhook config are refused, never raised.
- M1, M3, L7 (8089a8e6): Postmark BadEmailAddress counts as hard, and an Unsubscribe bounce counts as an unsubscribe. A SendGrid delayed bounce with no message id is matched to our recorded sends by address hash; the id is cut at ".filter". Only suppressing events are retried. The current hash key is named explicitly. Mailgun brackets were already handled in 3aa7142e.
- M4, L6 (fc625f10): a lift must name the verified caller, carry kind, a new id and providerSync, and gets a server-set createdAt.
- L4, L5 (eb003edb): both the send country and the contact country are revoked; each applied event is audited.
- L8, M2 test (49267a2c): one test per unpinned check, each proved by removing its check; Mailgun's 401 after the window is pinned.
- Docs (743278c4): README and contract 5. Mailgun retry signing must be confirmed before connecting (the window is not widened).
- Left: M5 (intended, fail closed), L1 (schema change needs a founder decision). 216 email tests and 110 contract tests pass.
