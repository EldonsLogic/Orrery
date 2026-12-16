# ADR-0123: Messaging connector 0.2.0: a STOP with a missing, malformed or implausible provider time still revokes, and button replies are scanned for opt-out

Status: Proposed
Owner: eldon
Approved by: Eldon's decision, 2026-12-16 ("Change contract now", relayed by the coordinator for both STOP gaps on PR #739, and again for a STOP with an impossible provider time, decision 6). The partner approved head 1515b63e; decision 6 came after it and still needs the partner's review and a RULES 42 security review by a different model (`docs/decisions/` is shared).

## Context
[connector-messaging](../../contracts/connector-messaging.md) 0.1.0 ([ADR-0078](ADR-0078-messaging-and-sms-connector.md)) had two ways to lose a contact's STOP (DSC-024, PR #739):
1. **A STOP whose provider time is missing or malformed.** Rule 27 dropped any message whose per-message time failed the capability's `timestampFormat`. A WhatsApp or Messenger STOP also had to copy a real provider time (rule 30), so the opt-out was alerted and audited but never recorded.
2. **A STOP sent as a button.** v1 inbound content was text only. A WhatsApp quick-reply or interactive reply arrived as `unsupported` and revoked nothing, even when its label was "STOP" or "Unsubscribe".

Opt-outs must be honoured at once (OPR-015 section 9; contract section 6). Eldon chose to change the contract now rather than wait.

Sources, accessed 2026-12-16:
- [WhatsApp button messages webhook reference](https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks/reference/messages/button)
- [WhatsApp interactive messages webhook reference](https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks/reference/messages/interactive)
- [Messenger messages webhook reference](https://developers.facebook.com/docs/messenger-platform/reference/webhook-events/messages)
- [Messenger messaging_postbacks webhook reference](https://developers.facebook.com/docs/messenger-platform/reference/webhook-events/messaging_postbacks)

## Decision
1. **Fail towards revoking on a missing or malformed time.**
   - The alert and audit still happen. An inbound message whose time is missing or malformed is still alerted and audited as `bad_timestamp`.
   - Only an opt-out is kept. When the content is an opt-out (a text or `button_reply` flagged `opt_out_keyword`), the message is still recorded and its revokes are written. Any other message, and any delivery status, is dropped as before.
   - The time stays null. The message carries `providerSentAt: null`, no `providerTimestampRaw`, and the new marker `providerTimeRejected` (`missing` or `malformed`). No other time is presented as the provider's.
   - The schema allows the marker only on a message with null `providerSentAt` and no raw value that is flagged `opt_out_keyword` and not `opt_in_keyword`.
   - The revoke behaves like an undated SMS STOP:
     - its `providerSentAt` is null (rule 30 widened from "an SMS source" to "an SMS source with no time, or a source with `providerTimeRejected`");
     - it compares as its message's `webhook.receivedAt`;
     - its first-receipt evidence is kept as long as the contact's consent records (rule 37), so a replay after dedup expiry compares as old.
   - It never opens or extends a window (rule 24 is unchanged) and never grants (rule 18 needs a dated source).
2. **Button replies.** A new `content.type`, `button_reply`, covers WhatsApp `type: button` (`button.text`, `button.payload`) and `type: interactive` with `button_reply` (`title`, `id`) or `list_reply` (`title`, `id`).
   - A reply with a payload or id but no label is still a `button_reply`, with empty `text`, so its payload is still scanned.
   - What is stored: `text` holds the sanitised label, and the optional `payload` field (at most 256 characters, allowed only on a `button_reply`) holds the sanitised payload or reply id.
   - What is scanned: the label and the payload or id are both scanned. Every flag of either is kept (never `opt_in_keyword`), and an opt-out match on either revokes. This is deliberate. A STOP button labelled "No more offers" with payload `STOP` still revokes, and a label is what the contact actually tapped.
   - What is ignored: `list_reply.description` is never scanned or stored.
   - Button replies are scanned whatever `inboundContent` says, because they are a revoke path.
3. **A button never creates consent.** Three layers enforce this:
   - The connector scans button content with no opt-in keywords.
   - The schema forbids the `opt_in_keyword` flag on a `button_reply`.
   - Rule 18, and the ledger's keyword binding, refuse a keyword grant whose source message is not `content.type: text`.
4. **Messenger.**
   - Quick replies arrive as text with `message.quick_reply.payload`, so the text is scanned as text. The payload is scanned for opt-out only and is not stored; a STOP payload revokes, and the message then never grants. Messenger keyword grants stay refused, because a Messenger contact has no number country.
   - Postbacks (`messaging_postbacks`) are not accepted in 0.2.0 and stay MSG-013. The postbacks page shows `timestamp` as a quoted 10-digit string, described as the time the notification was sent. That conflicts with the Messenger `integer_13_digits` format, and it is UNVERIFIED which is right.
5. **Version.** connector-messaging goes from 0.1.0 to 0.2.0, a minor bump. Because the major is 0, it can break consumers:
   - a consumer that assumes `content.type` is only `text` or `unsupported`;
   - a consumer that assumes a WhatsApp or Messenger message always has `providerSentAt`.
6. **A STOP with an impossible provider time (Eldon 2026-12-16, "Change contract now").**
   - An opt-out whose time is well-formed but more than 300 s after, or more than `maxEventAgeHours` (the provider's retry horizon) before, the first receipt of its dedup key is recorded like decision 1, with `providerTimeRejected: "implausible"`: alerted and audited as `bad_timestamp` (the raw value goes to the audit record only), undated, compared as its first receipt, so it revokes.
   - A time older than the retry horizon cannot be a delayed delivery; inside the bounds the time stays the provider's and rule 16 staleness applies.
   - The first receipt of every opt-out, dated or not, is kept as long as the contact's consent records (rule 37 widened). A replay after dedup expiry is then aged at its first receipt: an old real STOP keeps its time and stays stale, and a replayed implausible STOP is skipped by its `consentId`.
   - Any other message with such a time is still dropped (`too_old` or `in_future`).

## UNVERIFIED
- Whether Meta ever sends a message without its documented `timestamp`. The path exists so that a STOP is not lost if it does.
- Whether the button and interactive `timestamp` (described as "when the webhook was triggered") is the tap time.
- Whether `button.payload` can differ from `button.text`: the page describes both as the label. The platform treats the payload as set by the business.
- Whether a Meta message id is stable across retries. Rule 37 relies on this for undated revokes, as it already did for SMS providers.
- The Messenger postback timestamp format.

## Alternatives rejected
- **Use our receive time as the provider time:** this presents an invented time as the provider's, which Eldon ruled out. The null-plus-marker approach keeps the comparison rule explicit.
- **Keep dropping the STOP and only alert:** the STOP is lost until a person acts, which breaks "revoke at once".
- **Record every message with a bad time, undated:** this would let a malformed body open nothing but still create transcript records from unvalidated input. Only an opt-out justifies keeping it.
- **Scan the label only:** a business may label a STOP button in words that are not on the opt-out list ("No more offers") while its payload says `STOP`. Scanning both fails towards revoking.
- **Let a button opt-in grant consent:** a button label and payload are set by the business, not typed by the contact, so they are not the contact's own words for a keyword opt-in (rules 18 and 19).
- **Judge an impossible time against our receive time of each delivery:** a dated STOP that was stale on arrival and is replayed after dedup expiry would become implausible, compare as the replay time and end the contact's later opt-in, which rule 37 exists to prevent. Judging at the kept first receipt keeps such a replay stale.
- **Keep dating a STOP with an impossible time:** a far-past time makes the STOP silently stale against a later grant, so the opt-out is lost with no alert.
- **Accept Messenger postbacks now:** the timestamp format conflicts with the documented Messenger format, so it is held until it is settled.

## Consequences
- Contract: [connector-messaging.md](../../contracts/connector-messaging.md) and [its schema](../../contracts/connector-messaging.schema.json) 0.2.0 (rules 18, 27, 30 and 37 amended in place, so the rule indexes are unchanged). The tests are `contracts/tests/test_messaging_rules.py` (the `test_v020_*` cases).
- Connector (DSC-024): `connectors/messaging/messaging_connector/webhook.py` (`_wa_button`, `_content`, the rejected-time path) and `consent.py` (rule 30 and the keyword binding). The tests are the `test_v020_*` cases in `connectors/messaging/tests/test_msg_refusals.py`.
- Over-revoke by design: a business id such as `cancel`, `end` or `quit` on a button revokes every purpose on the channel and marketing on every other channel, as the same word typed would. Tenants should not use opt-out words as button ids for other actions (a template check belongs to the template row).
- `contentHash`, and so a revoke's `evidenceHash`, covers the sanitised label or text only (rule 42), not the payload that may have triggered the STOP; the payload stays on the message for a button reply.
- Security review (Sonnet 5.5) of 5ae5d925: two Medium findings (a button with no label lost its STOP; a Messenger quick-reply payload was not scanned) and two Lows (payload flags dropped; rule 30 did not check that the source is the record's `sourceMessageId`) are fixed with tests. Its three open Lows of 739ab1a9:
  - Fixed: `first_receipt_for` now looks up the source message in the revoke's own tenant only.
  - Fixed in the connector, stricter than rule 18 (no contract change): a keyword opt-in lifts a contact STOP only when its `providerSentAt` is after the compare time of every contact STOP on its key since the contact's last grant, each capped at its `revokedAt` plus the 300 s skew (an undated STOP is bounded by its `revokedAt`, so a purged source message cannot lock the contact out). On one provider's clock, an opt-in sent before a STOP can no longer lift it, also when an earlier STOP or another revoke arrived last; a STOP time beyond the skew cannot lock the contact out. Residual: a STOP and an opt-in on different providers' clocks are still compared across clocks within that cap; closing it fully means refusing every opt-in within 300 s of a STOP, a product choice for Eldon.
  - Decided by Eldon (decision 6): a well-formed but impossible provider time on an opt-out is now `implausible` and revokes undated. Before, a STOP stamped 1970 that arrived after the contact's own keyword grant was skipped as stale with no alert, and marketing stayed granted. Tests: the `test_v020_low_b_*` cases in `connectors/messaging/tests/test_msg_refusals.py` and `contracts/tests/test_messaging_rules.py`.
- Still open: Messenger postbacks; the MT-17 hold for stop-like text that is not an exact opt-out word (Q-MT-9); provider-block revoke events.
- Extends [ADR-0078](ADR-0078-messaging-and-sms-connector.md) without editing it.

## Supersedes
None (extends ADR-0078).
