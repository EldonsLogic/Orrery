# connectors/messaging

Status: built from the contract, sandbox only (DSC-024, doing)
Owner: eldon

Messaging and SMS connector (WhatsApp and Messenger through Meta's business platform, plus a provider-agnostic SMS port) built from [contracts/connector-messaging.md](../../contracts/connector-messaging.md) 0.1.0 (DSC-022, ADR-0078 Proposed). Test accounts, synthetic contacts and an in-memory sandbox provider only: no real sends, no network, no engine writes (ADR-0076 item 18). Instagram stays blocked (Q-724). Auto-reply stays off: its sends carry `riskClass: null` and are refused until an AP-MSG row and a floor ADR amending ADR-0027 exist (Q-720).

Dependencies: `jsonschema`, `referencing` and `rfc3339-validator` (MIT, already used by `contracts/tests`); everything else is the Python standard library (SQLite for the durable store).

## Parts (`messaging_connector/`)
- `contract.py`: schema validation (format `date-time` enforced, or every object is refused), payload, manifest and dedup hashes, UTC instants, strict per-channel timestamp parsing.
- `webhook.py`: verifies the call over the raw bytes before parsing (Meta `X-Hub-Signature-256`; the sandbox SMS provider's signature over timestamp and body inside its replay window; or a per-tenant secret path plus IP allowlist), then per entry: tenant from the bound recipient account, credential and method checks, timestamp format and age, durable dedup, sanitising and flags, window update, STOP fan-out and keyword opt-ins.
- `send.py`: the send gate, every runtime check at execution, then the send worker and the sandbox provider.
- `consent.py`: append-only consent ledger (order by platform `recordedAt`, standing revokes, stale STOPs, keyword-grant binding, STOP scope).
- `registry.py`: tenant-scoped records, account bindings, capability checks and the send worker (only reader of `tokenRef`).
- `durable.py`: SQLite file store: unique `dedupKey`, sends registry, parked statuses with the reconciliation sweep, undated-STOP evidence. An in-memory store is refused; a lost file stops inbound processing.

Refusals carry a code only: an MSG catalog code, or an internal code for rules with no catalog entry (`no_policy_row`, `production_hold`, `payload_mismatch`, `taint_mismatch`, `consent_chain`, ...).

## Not built yet
Real Meta and SMS provider adapters (and how each marks a test account, UNVERIFIED per provider), the fixed reply to unsupported media, provider-block revoke events, Messenger read events, cost reporting from providers, retention expiry (D-10 open), events delivery to the event stream (records are kept in `audit_log`), rate limits beyond the per-tenant daily cap (placeholder, Q-156).

Tests: `python3 -m pytest connectors/messaging/tests -q`. `tests/test_msg_coverage.py` maps every `x-validator-rules` entry and every MSG code to tests and fails when the contract adds one without a test.
