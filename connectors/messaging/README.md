# connectors/messaging

Status: built from the contract, sandbox only (DSC-024, done; real accounts: DSC-034)
Owner: eldon

Messaging and SMS connector (WhatsApp, Messenger and Instagram through Meta's business platform, plus a provider-agnostic SMS port) built from [contracts/connector-messaging.md](../../contracts/connector-messaging.md) 0.3.0 (DSC-022, WEB-035; ADR-0078, ADR-0123 and ADR-0149 Proposed). Test accounts, synthetic contacts and an in-memory sandbox provider only: no real sends, no network, no engine writes (ADR-0076 item 18). Auto-reply stays off: its sends carry `riskClass: null` and are refused until an AP-MSG row and a floor ADR amending ADR-0027 exist (Q-720).

Dependencies: `jsonschema`, `referencing` and `rfc3339-validator` (MIT, already used by `contracts/tests`); everything else is the Python standard library (SQLite for the durable store).

## Parts (`messaging_connector/`)
- `contract.py`: schema validation (format `date-time` enforced, or every object is refused), payload, manifest and dedup hashes, UTC instants, strict per-channel timestamp parsing.
- `webhook.py`: verifies the call over the raw bytes before parsing (Meta `X-Hub-Signature-256`; the sandbox SMS provider's signature over timestamp and body inside the capability's replay window; or a per-tenant secret path plus IP allowlist), then per entry, each on its own (a bad entry is dropped as MSG-013, a failing one answers 500 after the others finish): tenant from the bound recipient account, credential and method checks, timestamp format and age, durable dedup, sanitising and flags, window update, STOP fan-out and keyword opt-ins. Every drop is alerted and audited. An opt-out whose provider time is missing, malformed or implausible (beyond the 300 s skew or the retry horizon at its first receipt) is still recorded, undated and alerted (`providerTimeRejected`), and WhatsApp button and list replies are scanned for opt-out only and never grant (contract 0.2.0, ADR-0123).
- `withdrawal.py`: an Instagram message its sender withdraws loses its words in the connector's record, in either arrival order; hash, flags and consent stay, and the reply window falls back to the last message that still stands (contract 0.3.0, section 13). Copies elsewhere are their holder's to remove, on the object or the event; `Connector.is_withdrawn` answers whoever holds one.
- `send.py`: the send gate, every runtime check at execution, then the claim on the idempotency key in the durable store, the send worker and the sandbox provider. One key is sent at most once, also in parallel, after a restart and after an unclear provider answer (contract section 3).
- `consent.py`: append-only consent ledger (order by platform `recordedAt`, standing revokes, stale STOPs, keyword-grant binding, STOP scope).
- `registry.py`: tenant-scoped records, account bindings, capability checks and the send worker (only reader of `tokenRef`).
- `durable.py`: SQLite file store: unique `dedupKey`, sends registry, the idempotency key of every send (by tenant, never purged), parked statuses with the reconciliation sweep, undated-STOP evidence, marks of withdrawn messages (one hash and a time, purged with the dedup keys; a file made before 0.3.0 gets both 0.3.0 tables when it is opened). An in-memory store is refused. The file is made only by the setup step `DurableStore.create`; a missing file is refused at start and stops inbound processing while running.

Refusals carry a code only: an MSG catalog code, or an internal code for rules with no catalog entry (`no_policy_row`, `production_hold`, `payload_mismatch`, `taint_mismatch`, `consent_chain`, ...).

## Stricter than the contract
- One provider account binds to exactly one channel account (the contract fixtures let two SMS refs share a test account id); a path-secret callback resolves by its endpoint.
- A WhatsApp or SMS template send's `country` must be the country of the contact's number on that channel; an unknown country is refused (MSG-005). A keyword opt-in is granted in the country of the number that wrote.
- A WhatsApp or SMS number that is not international (a local `05...` form) is dropped and alerted, never made a contact. One number on WhatsApp and SMS is one person: a message from a number known only on the other channel is bound to that contact (never to a contact that already has another number on this channel); a STOP from it revokes every contact of the tenant holding that number, and a template send is refused (MSG-006) while any contact holding the destination number has a standing contact revoke.
- An approval's approver must not be the sender (AP-MSG-03 SOD-DIFF, still proposed).
- A STOP is applied on every delivery, also a repeat, and marked seen only after its revokes (its revokes are keyed on the provider event, so a repeat appends nothing). On every channel a repeat after a failure takes up the record of the first delivery, so one message has one `messageId`.
- A production capability of Instagram is refused until Q-MT-17 and Q-MT-18 are closed, whatever counsel answers (`OPEN_BEFORE_LIVE`).
- The MSG-009 link check refuses any host-like token (`label.tld`), IP or defanged link, so ordinary text such as `Thanks.See you` or a param like `SO-0012.pdf` is refused too (fails closed; to be tuned with real templates).

## Not built yet
- Real Meta and SMS provider adapters (and how each marks a test account, UNVERIFIED per provider), the Meta `hub.challenge` handshake, the fixed reply to unsupported media, provider-block revoke events (nothing sets a conversation `blocked` yet), Messenger and Instagram read events, Instagram edits and reactions, telling our own Instagram sends (`is_echo`) from sends made outside Seshna (every echo is dropped with an alert), Messenger and Instagram postbacks (`messaging_postbacks`, MSG-013 until their timestamp format is settled, ADR-0123), cost reporting from providers (so `meter.message_sent` only fires from the store when a cost arrives).
- Persistence beyond the durable store: the consent ledger, daily counts and registry records are in memory here; they move to the platform database with the service that hosts the connector. Until then a restart loses recorded STOPs: a provider retry of a STOP re-applies it, but a STOP the provider does not resend stays lost.
- The MT-17 hold: stop-like text that is not an exact opt-out word (a STOP inside a sentence) does not yet hold business-initiated sends or raise an inbox banner; the matching rule is open (Q-MT-9). Exact matching normalises NFKC, case, alef forms, diacritics, quotes, punctuation and emoji.
- A send whose process stopped between the claim and the record answers `request_in_progress` for good and raises no alert by itself; a sweep that finds such claims by `claimedAt` comes with the host of the real connector (DSC-034).
- A blank message id on WhatsApp and SMS: it still counts as an id, so the second message with one on the same account is taken for a repeat, without an alert. On Instagram and Messenger such a message is refused (rule 53).
- Scheduling: the reconciliation sweep and `Connector.purge` (dedup keys and withdrawal marks, after `dedupRetentionHours`) are callable but not scheduled; parked statuses applied by a registration or sweep emit no `delivery_status` object yet.
- Confirmations and approvals are not consumed or expired after a send; retention expiry (D-10 open); delivery to the event stream (records are kept in `audit_log`); rate limits beyond the per-tenant daily cap (placeholder, Q-156).

Tests: `python3 -m pytest connectors/messaging/tests -q`. `tests/test_msg_coverage.py` maps every `x-validator-rules` entry and every MSG code to tests and fails when the contract adds one without a test.
