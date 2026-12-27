# ADR-0149: Messaging connector 0.3.0: Instagram messages and replies, and a message its sender withdraws loses its words

Status: Proposed
Owner: eldon
Approved by: pending (Tier 3: contract, untrusted inbound text, personal data; security review by a different model, Eldon's line-by-line, and the partner's review of the shared paths)

## Context
[connector-messaging](../../contracts/connector-messaging.md) kept Instagram blocked since [ADR-0078](ADR-0078-messaging-and-sms-connector.md): the page read then stated no signature header, payload time or retry period (Q-724). WEB-035 (one inbox for WhatsApp, Messenger, SMS and Instagram) waits only for Instagram.

Meta's pages state those facts now. All were read on 2026-12-24 and are linked in section 13 of the contract: [webhook setup](https://developers.facebook.com/documentation/instagram-platform/webhooks/setup), [webhook examples](https://developers.facebook.com/documentation/instagram-platform/webhooks/examples), [Messenger Platform webhooks](https://developers.facebook.com/documentation/business-messaging/messenger-platform/webhooks) (names Instagram professional accounts too), [Instagram messaging webhooks](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/webhooks) and [overview](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/overview), [sending](https://developers.facebook.com/documentation/business-messaging/instagram-messaging/features/send-message) and the [messaging API with Instagram Login](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/messaging-api).

One fact is new for us: a person can take a sent message back, and Meta requires the app to delete it.

## Decision
1. **Instagram joins as `msg.meta_instagram`** with the existing pattern: `X-Hub-Signature-256` over the raw bytes, tenant from the verified recipient account, durable dedup on the message id, untrusted text. No account, token or call to Meta is part of this change, and the production hold stays.
2. **Retries 36 hours, age limit 60 hours.** Two pages of Meta disagree (36 hours, or unsubscribed after 1 hour). We take the longer retry, so a late repeat is never taken for a new message. The age limit is not stated; 60 hours is the 36 hours plus the 24 hours of margin WhatsApp has. It cannot drop a message Meta still retries, and it sits inside the 193 hours the dedup keys are kept. Both values are fixed in the schema.
3. **Replies only, within 24 hours after the person wrote.** No template send, no marketing. The 7-day windows (ad click, Human Agent tag) stay out until Q-697.
4. **The length of a send is counted in bytes.** At most 1000 bytes in UTF-8 (`maxTextBytes`) and at most 999 characters, because Meta's page states both. New code MSG-017. The text is refused, never cut.
5. **A withdrawn message loses its words in the connector's record** (`kind: message_deletion`, `content.type: withdrawn`, event `message.withdrawn`). It is honoured whatever its time, on every delivery and in either arrival order. Hash, flags, times and audit record stay.
   - **What it reaches today:** the connector's record of the message, the only place in the connector that holds the words of an incoming message. A search index, model context, a cache or an unsent draft are not built there; whoever builds one removes its copy on the object or the event.
   - **Being told once is not enough.** The object and the event may come again after a crash or a repeat (same ids, same `dedupKey`), and they can be lost. So every holder of a copy also asks `is_withdrawn` before using it.
   - **One message, one record.** A repeat after a failure takes up the record of the first delivery, on every channel, so the object names the message that was handed on. The event carries the provider's message id too.
   - **Only the person who wrote it.** A deletion from another sender, with none, or of a message of ours erases nothing (MSG-013). Only the JSON value `true` marks a deletion.
   - **The mark for a message that comes after its deletion** is one hash of account, message id and sender, and a time. It goes with the dedup keys after `dedupRetentionHours` (193 or more). That is the shorter and simpler rule: a mark kept as long as the contact's consent records would have to name the contact, and nothing in the connector deletes a contact. It is long enough, because a message is dropped once it is 60 hours old. `Connector.purge` removes both; the service that hosts the connector must run it on a timer, which is not built yet (DSC-034).
6. **A withdrawal never changes consent.** A withdrawn STOP stays a STOP. A withdrawn message grants nothing, gets no automatic reply, and no longer holds the reply window open.
7. **The business's own messages (`is_echo`, `is_self`) never become inbound messages**, and the type of a Meta body must be the channel of the account it names.
8. **A message id that names nothing is no id, on every channel.** Missing, null, blank or no id at all: the message is dropped with an alert and is never a repeat of another. The STOP in it still revokes for its sender, because it is about the person and the message id is not needed for that.
9. **Versions.** connector-messaging 0.2.0 to 0.3.0 and the event stream 0.5.0 to 0.6.0. Both only add: every object that was valid stays valid, and the store file of 0.2.0 gets its new table when it is opened. A consumer that lists every channel, `kind` or `content.type` must learn `instagram`, `message_deletion` and `withdrawn`.

## UNVERIFIED (Meta does not state it, or states two things)
| Point | How it is handled until a sandbox run (DSC-024) shows it |
|---|---|
| Unit of the 13-digit time | Read as milliseconds, as for Messenger; any other shape fails closed: if Meta sent 10-digit seconds, every message would be dropped with an alert, while STOPs and deletions still count |
| 36 hours, or unsubscribed after 1 hour | 36 hours for repeats. If the 1 hour holds, messages and withdrawals are lost after an outage: a comparison run (Q-MT-17) is needed before production, and the validator holds Instagram until then |
| Which app secret signs with Instagram Login | A wrong secret fails closed (MSG-001) |
| Whether the words stand beside `is_deleted` | Never read |
| Whether a withdrawn message keeps the window open | It does not |
| How long links to media and stories work | None is stored or opened |
| Whether `sender.id` of a deletion is the person who wrote the message, as in the message itself | It must be. If Meta sends another shape, the words stay and an alert is raised (MSG-013), so the first sandbox run checks this |
| Length of a message id | An id outside the contract's pattern is replaced by its hash (as before) |

## Alternatives rejected
- **Age limit up to 192 hours, as WhatsApp:** admits events Meta says it no longer sends, for no gain.
- **Age limit 37 hours, the schema's lowest:** one hour of margin for the last retry and for clocks; a real message could be lost.
- **Drop a withdrawal that is too old or badly dated:** the words would stay although their sender took them back.
- **Delete the whole record:** the thread would hide that a message was there, a STOP would lose its source, and the audit trail its link.
- **Delete the hash too:** the same hash stands in the append-only audit record and in the consent evidence, so removing one copy proves nothing.
- **A hash with a key for each company, now:** the hash is SHA-256 with no key. It is equal in every company, and whoever can read it finds a short text by trying: a phone number, an order number, "نعم". A key needs a stored secret for each company that lives as long as the consent records it is evidence in, and it changes rule 42 for every channel; there is no place for such a secret here yet. So it is a contract version of its own (Q-MT-18, MT-71 in the threat model), and no real Instagram account is connected before it: the validator refuses one.
- **Keep the mark as long as the contact's consent records:** the mark would have to name the contact, and it would never end, because nothing in the connector deletes a contact (decision 5).
- **Hand the object on once:** a caller that stops before it told the others would never tell them; removing words twice does no harm.
- **Cut or split a long reply:** it changes what the person confirmed (`payloadHash`).
- **Accept edited messages now:** Meta's pages disagree (the examples page shows `message_edit` for Instagram, the Messenger Platform page calls its edit notice Messenger only), and an edit needs its own rule for consent; they stay MSG-013. Until then an edited message keeps its first words in the inbox.

## Consequences
- Contract, schema, examples and tests: [connector-messaging.md](../../contracts/connector-messaging.md) (section 13, rules 49 to 53), `contracts/tests/test_messaging_instagram.py`. Connector: `connectors/messaging/messaging_connector/withdrawal.py`, `webhook.py`, `durable.py`, `send.py`; tests `connectors/messaging/tests/test_msg_instagram.py` and `test_msg_withdrawal.py`.
- The threat model gets its Instagram pass ([section 4.11](../security/threat-model-messaging.md)).
- An own message reported back raises an alert each time. That is right in the sandbox, too loud for a live account: the real adapter must tell our own sends from sends made outside Seshna (Q-MT-5).
- Still open, for the real adapter: sandbox confirmation of the table above, read marks, edits, reactions, postbacks, the subscription handshake, and which login type is used (Q-695).
- The inbox screen shows Instagram threads in its own change (WEB-035).

## Supersedes
None (extends ADR-0078 and ADR-0123).
