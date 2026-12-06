# Business operations

Version: 0.1.0
Status: draft
Owner: eldon
Plan IDs: DSC-027 (this contract and its conformance vectors), PLT-038 (record-owner table and reconciliation on fixtures), WEB-046 (storefront stock reservation on fixtures); the engine side is the partner's (no plan row yet)

The narrow interface the platform uses to make business transactions on a tenant's engine: reserve and release stock, import a bank statement, submit an approved invoice, post a payroll journal, record a payment. It is separate from the [engine adapter](engine-adapter.md), which changes configuration only (ADR-0076 (`docs/decisions/ADR-0076-phase-1-module-scope.md`, merged in PR 392) item 6). Decision: [ADR-0089](../docs/decisions/ADR-0089-business-operations-contract.md).

## 1. Scope
In scope for 0.1.0: the six writes and two lookups in section 5, their idempotency, their outcomes (including the unknown outcome) and the conformance vectors.

Out of scope: how the engine computes anything. The engine stays the only calculation authority for ledger, stock and valuation (ADR-0031, ADR-0076 item 7). Payroll figures come from the market's payroll calculator, never from a model. Tax and e-invoice submission to a tax authority are not here: `submit_approved_invoice` makes a draft final inside the engine; clearance or reporting goes through the approved e-invoicing path (ADR-0076 item 21). Batch reads, record events (the outbox, PLT-038) and the engine-side implementation are later work. Not offered in 0.1.0, so no caller may assume them: reversing or cancelling a posted journal, voiding or cancelling a submitted invoice (a credit note goes through the approved e-invoicing path), refunds and payment reversals, and changing or extending a reservation (release it and reserve again). Each needs a minor version and an ADR.

## 2. Files
| File | Content |
|---|---|
| `business-operations.md` | This document: semantics, rules, conformance |
| `business-operations.schema.json` | Request, response, per-operation input, result and error shapes (JSON Schema draft 2020-12) |
| `business-operations-conformance.json` | Conformance vectors (section 10): callers, permissions, starting state, steps, faults and expected responses |
| `examples/business-operations-*.json` | Valid samples; `examples/invalid/business-operations-*.json` must fail the schema |
| `tests/test_business_operations_contract.py` | Schema, sync and behaviour tests; holds a small in-memory reference of these rules that every vector runs against |

All data is fictional. References (`itemRef`, `invoiceRef` and the rest) are opaque neutral strings; no engine type, table, module or product name crosses this interface (ADR-0016).

## 3. Principles
1. **Narrow.** Each operation does one business thing. There is no generic, batch or record-level write; a new business operation needs a minor version and an ADR. Batch reads may be added where profiling shows a need.
2. **Atomic or per item.** A call either applies fully or changes nothing, except `import_bank_statement`, which records a result for every line (section 5).
3. **Tenant and caller from context only.** `context` is stamped by the internal gateway. No input carries a tenant, user or role. Every record lives inside one tenant (section 4.3).
4. **Permission-checked.** The calling service and the kind of principal it acts for are checked against section 4.2. Agents never run a business write in 0.1.0; they draft, humans approve.
5. **Exactly one effect per intent.** An idempotency key and a natural key (section 6) both stop a second effect.
6. **Unknown is a real outcome.** A timeout after a submission may have committed. It is reconciled before any retry (section 7, ADR-0076 item 7).
7. **Fail closed.** Unknown version, schema failure, missing approval, lookup error: refuse, change nothing, record an audit id.
8. **Amounts are decimal strings.** Never floats. The contract checks shape and balance only; it computes no tax, price or payroll figure.

## 4. Call model
### 4.1 Envelope
Request: `{"context": {...}, "operation": "<name>", "input": {...}}`. Response: `{"ok": true, "result": {...}, "auditId": "aud_...", "replayed": false}` or `{"ok": false, "error": {...}, "auditId": "aud_..."}`. Transport is not fixed (internal HTTP or RPC on the private network); the JSON shapes are.

`context`: `contractVersion`, `requestId` (ULID), `correlationId`, `tenantId`, `caller.service`, `caller.onBehalfOf` (`kind` user, agent, support or system; `id`; `roleIds`, required with at least one role for `user`; `supportGrantId`, required for `support`), `deadlineMs`. A principal missing what its kind needs fails the schema (`invalid_request`). Version rule as in the engine adapter: major and minor must match while the major is 0, else `unsupported_contract_version` with `details.supported`. After merge, any change to a pattern, limit, enum (operation, error code, status, item status) or check order is at least a minor version (0.2.0); a patch is wording only. Several limits are UNVERIFIED (section 11), so callers should expect 0.2.0.

### 4.2 Authorisation
The service is authenticated by the gateway (mechanism shared with the engine adapter, its open question 16.3). Then:

| Operation | Allowed `caller.service` | Allowed `onBehalfOf.kind` | Approval |
|---|---|---|---|
| reserve_stock, release_stock | storefront, operate_gateway, pos_connector | user, system | none |
| import_bank_statement | banking_connector, operate_gateway | user, system | none |
| submit_approved_invoice | operate_gateway | user | `approvalId` for this invoice and this digest |
| post_payroll_journal | payroll_service | user, system | `approvalId` for this run and this digest |
| record_payment | payments_connector | system | none (the provider's fact, ADR-0076 item 7) |
| get_outcome | a service allowed the target write, or reconciliation_job, control_plane | user, system, support | none |
| reconcile_unknown | reconciliation_job, control_plane | user, system | none |

A lookup names its target `operation`; a caller that may not make that write (for example the storefront asking about a payroll journal) gets `permission_denied`. `agent` and `support` are refused for every write with `permission_denied`. A `support` principal is checked by the engine side against that tenant's support grants: the `supportGrantId` must exist in this tenant, be active (not revoked or expired) and cover the lookup, otherwise `permission_denied`. In 0.1.0 a grant covers a lookup operation for every target write; a grant scoped to target writes needs a minor version. A grant issued for another tenant does not exist here and is refused the same way. A `user` principal is checked twice by the engine side, deny by default: every role in `roleIds` must be assigned to that user id in this tenant by identity (a gateway that claims a role the user does not hold is refused), and one of those roles must grant the operation in the tenant's role-to-operation map (for a lookup, the target write). A role the map does not name, or a role that exists only in another tenant, grants nothing; any failure is `permission_denied` (BO-C-043). The map is tenant configuration, not this contract; the vectors carry a fixture map (`state.roles`, `state.roleAssignments`). `operate_gateway` acts only for a person: a call it sends with kind `system` is `permission_denied`; `system` is for connectors and services acting on their own facts. The gateway stamps `kind: agent` on every call an agent starts, even when a user asked the agent to act; only a call the user makes themself (for example, approving an agent's draft in the UI) is stamped `user`. The kind never comes from request content. Service names are proposed and UNVERIFIED until each service exists.

`release_stock` is allowed only to the service that made the reservation, or to `operate_gateway` (a user's action, for example reason `operator`); any other service gets `permission_denied`, so one channel cannot free another channel's hold.

An approval matches when the approval store holds it as `approved`, its subject is the `invoiceRef` or `payrollRunRef` in the input, and its digest equals `expectedDigest` or `sourceDigest`. The engine side never trusts the caller's digest alone: it recomputes the digest itself, as `sha256:` plus the hex SHA-256 of the canonical JSON of what it is about to post, produced by an RFC 8785 (JSON Canonicalization Scheme) library, never by a hand-written sorted-key dump. The invoice draft is engine-held. Its digested projection carries every amount, quantity and rate as a decimal string; a JSON number in it must be an integer of magnitude at most 2^53 - 1, which an IEEE double holds exactly and no other integer shares (2^53 and 2^53 + 1 parse to the same double; `100.0` is `100` in RFC 8785). A fraction or a larger integer as a JSON number cannot be digested without loss, so the post is refused with `approval_required` and nothing is stored (BO-C-047). A request or stored draft with a duplicate member name is refused. The integer check applies to the number token's exact decimal value, read before any binary conversion, so a token like `100.00000000000000001` is refused although it parses to the double `100`; an engine that cannot see the token refuses any number token with more than 15 significant digits. Non-ASCII keys are ordered by UTF-16 code units, where a plain sorted-key dump gives another digest (BO-C-037). The digest the approval holds is produced by the engine side over the same projection the approver was shown, never supplied by the caller. This is RFC 8785, unlike the audit chain's own form (proposed in ADR-0092, PR #519, not yet merged); the two canonical forms differ on purpose (ADR-0089). For `post_payroll_journal` that is `{payrollRunRef, postingDate, currency, lines}` taken from the call; for `submit_approved_invoice` it is `{invoiceRef, draft}` taken from the draft invoice the engine side itself holds. A recomputed digest that differs from the approval's, or an invoice with no draft held, is `approval_required` and stores nothing, so different lines under an approved digest, or a draft changed after approval, cannot post. Who may approve (and that the approver is not the requester) is the approval store's rule, not this contract's.

### 4.3 Tenancy
1. An engine site serves a set of tenants it was provisioned for (a set of one is valid: one site per tenant). Checks run in this order: the envelope and the `context` schema (`invalid_request`; the input is not read), contract version, tenant, permission (4.2, including the support grant), the input schema and the calendar check of dates and timestamps (`invalid_request`, section 5), idempotency replay and the key and natural-key holds (section 6), approval, an existing effect on the natural key (`duplicate_effect` or `natural_key_conflict`), then the operation's own checks (stock, hold window, release owner, bank account, journal balance). Replay comes before approval, so a completed key still replays after its approval changes.
2. A request whose `context.tenantId` is not in that set is refused with `tenant_not_served`, not retryable. Nothing is stored and no engine call is made (the check uses local configuration only, so it can never turn into `engine_unavailable`). The audit record goes to the engine side's own security log, flagged as a security event, never into any tenant's audit store. It is a routing or provisioning fault and pages an operator. `invalid_request` for a bad envelope or context and `unsupported_contract_version`, both refused before the tenant is known to be served, go to the same security log, never to a tenant's audit store. A served tenant's `permission_denied` and its invalid input (checked only after permission) go to that tenant's own audit store (BO-C-038), so the owner can find the refusal; the input of a caller that is not served or not permitted is never parsed, with one exception: for a lookup, the permission check reads `input.operation` (the target write, compared with the closed operation list) and nothing else.
3. Every idempotency record, natural key, bank-line lock, in-progress marker, reconciliation fence, reservation, bank account, approval lookup, `effectRef`, role check (`roleIds` against that tenant's applied roles) and support grant is keyed by the context tenant. The same idempotency key or natural key in two tenants names two independent effects.
4. A record held by another tenant is unseen: `get_outcome` and `reconcile_unknown` answer `not_found`, `release_stock` answers `not_found`, another tenant's approval answers `approval_required`. This is the true answer (each tenant has its own key namespace), so "send again with the same key" stays safe, and the owner tenant's outcome is unchanged.
5. The reference in the tests keeps one store per tenant and cannot prove isolation in a real store. The engine-side row must prove it with its own test against the real store, like the natural-key concurrency test (section 6).

## 5. Operations
Every write needs `idempotencyKey`. Inputs are in the schema (`$defs.input_<operation>`).

| Operation | Input (beyond the key) | Natural key | Result | Atomic |
|---|---|---|---|---|
| `reserve_stock` | `holdRef`, `expiresAt` (in the future and at most 24 hours ahead), 1 to 200 `lines` (`lineRef`, `itemRef`, `locationRef`, `quantity`, `unit`) | `caller.service` + `holdRef` | `reservationId`, `expiresAt` | yes: one short line refuses the call with `insufficient_stock` and `details.lineRefs` |
| `release_stock` | `reservationId`, `reason` | `reservationId` | the released reservation | yes |
| `import_bank_statement` | `bankAccountRef`, `statementRef`, `fileDigest`, 1 to 1000 `lines` (`lineRef`, `bankTransactionId`, dates, signed `amount`, `currency`) | per line: `bankAccountRef` + `bankTransactionId` | `items`: one per line, `imported` (with `effectRef`), `duplicate`, `rejected` (with `reason`) or `conflict` (with `reason`, `effectRef`, `mismatch`) | one transaction per call: the statement record, which holds the whole result (every item), and every imported line commit together or not at all; "per item" is the result shape. A call with no line imported still completes and still writes its statement record |
| `submit_approved_invoice` | `invoiceRef`, `approvalId`, `expectedDigest` | `invoiceRef` | the final invoice ref | yes |
| `post_payroll_journal` | `payrollRunRef`, `approvalId`, `sourceDigest`, `postingDate`, `currency`, 2 to 2000 `lines` (`accountRef`, `debit`, `credit`) | `payrollRunRef` | the journal ref | yes: debits must equal credits and every line has exactly one side above zero, else `unbalanced_journal` |
| `record_payment` | `providerRef`, `providerPaymentId`, `partyRef`, `amount`, `currency`, `receivedAt`, optional `invoiceRef` | `providerRef` + `providerPaymentId` | the payment ref | yes |
| `get_outcome` | `operation` | - | the stored result (`replayed: true`), or `status: not_found` | read only |
| `reconcile_unknown` | `operation`, `reason` (`caller_saw_unknown`, `aged_unknown_report` or `operator_request`), optional `note` | - | the reconciled result (section 7) | yes |

Item outcomes, checked in this order: first the engine side looks up `bankAccountRef` + `bankTransactionId`. A line that already exists is `duplicate` when its figures are the same, and `conflict` with reason `figures_differ` when it comes back with another `amount` or `currency` (`mismatch` names the fields, `effectRef` the line already imported; nothing changes and PLT-038 raises a discrepancy alert), so a bank changing the currency of a known transaction always alerts (BO-C-030). Only a new line is then checked against the account: `rejected` with reason `currency_mismatch` when its currency differs from the bank account's currency (nothing is imported for that line).

Stock holds: the natural key is the calling service plus `holdRef`, because each channel (storefront, point of sale, gateway) picks its own `holdRef` values from its own carts or tickets. The same `holdRef` from two services names two holds, and one channel's hold never blocks or answers for another channel's (BO-C-048); this matches the owner-only release rule (4.2). Idempotency records and `get_outcome` stay keyed per tenant (4.3 point 3), so the reconciliation job and the control plane can find any service's record. `expiresAt` must be later than the engine side's clock at receipt and at most 24 hours ahead (UNVERIFIED), else `invalid_request` with `params.field` `expiresAt`. The engine side releases an expired hold itself (reason `expired`); the caller need not be alive. A later `release_stock` of it is `not_found`. A replay of the reserving key after expiry still returns the stored `completed` result with its `expiresAt`; the caller reads `expiresAt` before relying on the hold. A second release of a reservation that the caller already released is `duplicate_effect` instead: the first release is an effect with its own natural key (`reservationId`). A release after expiry is `not_found` because expiry is the engine side's own action and leaves no release effect to repeat, so the reservation is simply gone.

Amounts: a money amount (payment, bank line, journal debit and credit) carries exactly its currency's ISO 4217 minor-unit digits (2 for SAR, AED, EGP and QAR, so `0.00` and `1150.00`; 3 for KWD; none for JPY). The engine side takes the digits from its currency table (the vectors carry `minorUnits`; the figures are from memory, UNVERIFIED against the ISO list) and checks them after the input schema: other digits, or a currency the table lacks, is `invalid_request` with `params.field` pointing at the amount or the currency (BO-C-044). A quantity is in its minimal form: no trailing zero after the point (`1` and `1.5`, never `1.0`), checked by the schema. The engine side never rounds and never respells a figure. With one spelling per value, equal figures are equal strings, so the canonical-JSON comparisons in section 6 agree with numeric comparison; the engine side still compares amounts and quantities as decimals, never as floats. Values below one are valid (`0.50`, quantity `0.25`); a payment of zero is not (BO-C-046). No negative zero, leading zero, exponent or bare `.5` is accepted.

Untrusted fields (RULES 25, [connector interface](connector-interface.md)): bank `description`, `bankTransactionId`, `providerPaymentId` and the reconcile `note` come from a bank, a provider or an operator. They are data, never instructions: the engine side stores them as given and never acts on their content, no error echoes them (an error names a field by `params.field` only), and no component passes them to a model as instructions. The schema refuses control, bidi and format characters in them (including U+061C, U+200B to U+200F, U+2028 and U+2029 (line and paragraph separators, which split lines in logs), U+202A to U+202E, U+2060 to U+206F and U+FEFF), and the engine side refuses any other Unicode format (Cf) character and every character of the Tags block U+E0000 to U+E007F, assigned or not (an invisible prompt-injection carrier), with `invalid_request` and `params.field` naming the field (BO-C-049), and holds the two ids to printable ASCII, so one id cannot split into two spellings. `record_payment` is the provider's fact only after the payments connector verified it with the provider (a signed notification it checked, or the provider's own API); a later payments connector contract (plan row DSC-021) will define that check, and this contract assumes it has passed. Known limit, tracked as DSC-031: other default-ignorable code points (variation selectors, U+034F, U+115F, U+1160, U+3164, U+FFA0) still pass.

Release reasons: every `release_stock` reason has the same stock effect: the held quantity is no longer reserved and becomes available again. `reason` is recorded for audit and reports only. `fulfilled` does not post a delivery or lower stock on hand; the delivery is the engine's own document, outside 0.1.0 (BO-C-045).

Keys and ids are compared as exact code points: no trimming, case folding or normalisation (a UUID key in upper case and in lower case are two keys). The engine side's store must use a binary comparison for idempotency keys, natural keys, `bankTransactionId` and `providerPaymentId`, never a case-insensitive or space-padding collation. `statementRef` is a label stored on the statement record, not a natural key.

Schema patterns use ECMA-262 regular-expression semantics and ASCII digit classes (`[0-9]`, never `\d`); a validator with other semantics (a trailing newline before `$`) must add the same checks itself.

`fileDigest` is audit-only: it is stored with the statement record and takes no part in the natural key or in the deduplication of bank lines, so the same lines under another digest are judged by the lines and natural keys above. It is part of the input, so the same idempotency key with another digest is still `idempotency_conflict`.

Dates and timestamps are checked by the engine side for existence as well as shape: a value the schema pattern accepts but the calendar does not (`2026-02-30`, `2026-13-45`, hour `25`) is `invalid_request` with `params.field` naming the field, and nothing is stored (BO-C-039).

`lineRef` is unique within a call, else `invalid_request` (JSON Schema cannot state uniqueness by key, so the engine side checks it). A payment `amount` is above zero. Limits (200, 1000, 2000 lines) are first guesses, UNVERIFIED until profiled on the engine. `bankTransactionId` is required in 0.1.0; banks that give no transaction id need a fingerprint rule first (open question, section 11).

## 6. Idempotency and natural keys
1. The caller picks one key per intended effect (UUID or ULID) and keeps it across every retry of that effect. A new key means a new intent.
2. The engine side binds the key, per tenant, to the operation and the input hash: SHA-256 over the canonical JSON (canonical JSON from an RFC 8785 library, as in 4.2) of `{"operation", "input"}` with `idempotencyKey` left out. Hashes and digests are over the strings as sent, byte for byte; because section 5 allows one spelling per value, this agrees with numeric equality. "Same figures" for payments and bank lines is numeric equality of decimals.
3. The same key and input returns the stored result with `replayed: true` and changes nothing; while that outcome is `unknown` it returns `reconcile_required` instead. The same key with another operation or input is `idempotency_conflict`, also after a `not_applied` outcome.
4. A key is stored only once the operation is started: the call passed validation, version, permission, approval, the natural-key checks and the operation's own checks, and the effect is attempted. Every refusal stores nothing under the key, including `duplicate_effect`, `natural_key_conflict`, `insufficient_stock`, `unbalanced_journal`, `not_found` and the release-owner `permission_denied`, so the caller may fix the input, or wait for stock, and resend under the same key; the checks run again (BO-C-045).
5. Natural keys (section 5) are the second guard. The engine side MUST enforce each natural key atomically in the effect's own transaction (a unique constraint or an equivalent lock), never by a check before the write, so two concurrent calls with different keys cannot both commit. The sequential vectors cannot prove this; the engine-side row needs its own concurrency test. A new key for an effect that already exists is `duplicate_effect` with `details.effectRef`, never a second effect. For `record_payment`, a new key whose `amount`, `currency`, `partyRef` or `invoiceRef` (the allocation) differs from the recorded payment is `natural_key_conflict` with `details.effectRef` and `details.mismatch` (the fields): the provider changed a figure under the same id, which is a money discrepancy, so nothing is recorded and PLT-038 raises an alert. For every other operation with a single natural key, a new key whose input differs from the stored effect's input (everything except `idempotencyKey`, compared as canonical JSON) is also `natural_key_conflict`, with `details.mismatch` naming the differing top-level fields (for example `lines` or `expiresAt` on a hold). Payroll and invoice figures are bound by the approval digest (4.2), so a changed figure fails with `approval_required` before it can conflict. An identical input under a new key is `duplicate_effect`. A natural key stays bound after its effect ends: once a hold has expired (section 5) the same `holdRef` from the same service still answers `duplicate_effect` or `natural_key_conflict` pointing at the expired reservation, and a new hold needs a new `holdRef`. A natural key held by an attempt still `in_progress` is `in_progress`; a running statement import holds every bank line it carries the same way, so another statement with an overlapping line gets `in_progress` (BO-C-042). A natural key held by an unknown outcome is `reconcile_required`; for a statement import, whose natural keys are its bank lines (its statement record belongs to the one attempt), the unknown outcome also holds every bank line it carried, so another statement with an overlapping line is refused the same way. Bank lines that already exist come back as `duplicate` items instead.
6. Keys and results are kept at least as long as any caller may retry: proposed 30 days, UNVERIFIED. A record that is `unknown` or `in_progress`, its fence and its natural-key and bank-line holds never expire; they end only when reconciliation settles them. A natural-key binding lasts as long as the effect's own record.

## 7. Outcomes and the unknown outcome
Result `status`:

| Status | Meaning | What the caller does |
|---|---|---|
| completed | The effect exists; `effectRefs` name it | nothing more |
| unknown | The engine side cannot tell whether the effect committed; key and natural key are blocked | the reconciliation job settles it (it picks up every `unknown` record itself; a caller allowed `reconcile_unknown` may ask it at once); never retry before it settles |
| not_applied | Reconciliation proved no effect exists | the same key with the same input may be sent again; it then runs once |
| in_progress | The first attempt is still running; key and natural key are held | wait, then `get_outcome`; it settles or turns `unknown` (engine-side rule 4) |
| not_found | A lookup found no record for that key and operation | the request never arrived: send it again with the same key |

Caller rules (ADR-0076 item 7: a timeout after submitting is an unknown outcome, reconciled before any retry):
1. After a transport failure or a passed deadline, the caller treats the call as unknown and calls `get_outcome` with the same key. It never retries under a new key.
2. `not_found`: send again with the same key. `completed`: done. `in_progress`: wait. `unknown`: wait for reconciliation and call `get_outcome` again. Only `reconciliation_job` and `control_plane` may call `reconcile_unknown` (4.2); a storefront, banking or payments connector never does: the reconciliation job finds every `unknown` record on its own (PLT-038), and the connector polls `get_outcome` until it settles.
3. The only errors a caller may retry blind are `retryable: true` ones (`engine_unavailable`, `in_progress`), always with the same key (an `in_progress` caused by another key's attempt: wait, then `get_outcome`).

Engine-side rules:
1. `engine_unavailable` is returned only when nothing was started; nothing is stored under the key.
2. When the engine side loses track of a commit, it stores `unknown` and returns it; it never guesses `completed` or `not_applied`.
3. `reconcile_unknown` looks in the engine's own records for the effect that the lost attempt itself wrote, by its `operationId`: for a single-key operation, the effect on the natural key and written by that `operationId`; for a statement import, the statement record of that `operationId`, which holds the whole result. Found gives `completed` with that attempt's own result: its own `idempotencyKey`, `operationId`, `effectRefs` and, for an import, its own items. An effect on the natural key written by another attempt does not settle this one. Absent gives `not_applied` and frees the key, the natural key and the bank lines; a resend under the same key then runs once, and for an import imports only the lines that are still missing (BO-C-042). Before it answers `not_applied` it writes a fence on the lost attempt's `operationId`, in the same transaction as the lookup; the attempt's own commit checks that fence and aborts when it is set. So an attempt that was still in flight can never commit after reconciliation called it absent, and the resend runs exactly once. When it can decide neither, the outcome stays `unknown` and a human is alerted (PLT-038 owns the alert and the aged-discrepancy report). Reconciling a settled key returns its stored result and changes nothing; a key still `in_progress` answers `in_progress` until it settles or turns `unknown` (rule 4).
4. An attempt that has neither committed nor aborted once its `deadlineMs` plus a grace of 30 seconds (UNVERIFIED) has passed is stored as `unknown`; from then on rule 3 applies, and the fence stops it committing after reconciliation calls it absent. `in_progress` never lasts past that point.
5. Every result is written in the same engine transaction as the effect; events go through an outbox in that transaction (ADR-0076 item 7; event names are left to PLT-038 and `events.md`).

## 8. Errors
| Code | When | Retryable |
|---|---|---|
| `invalid_request` | Schema failure, unknown operation (including any generic or batch write), tenant or roles in input, principal without its roles or grant, hold expiry outside the window, amount digits other than the currency's minor unit or an unknown currency | no |
| `unsupported_contract_version` | Contract major or minor differs | no |
| `tenant_not_served` | `context.tenantId` is not a tenant this engine site serves (4.3); nothing stored, security event | no |
| `permission_denied` | Service or principal kind not allowed (4.2), a user role not held or not granting the operation, `operate_gateway` acting as `system`, or the service may not release that reservation | no |
| `approval_required` | No matching approval for this subject and digest | no |
| `idempotency_conflict` | Key reused with another operation or input | no |
| `in_progress` | The first attempt under this key, or for this natural key, still runs | yes: with the same key if it is the first attempt's key; a caller blocked by another key's attempt waits and calls `get_outcome` for its own key |
| `reconcile_required` | The key or the natural key has an unknown outcome | no: wait for reconciliation, then call `get_outcome` (only `reconciliation_job` and `control_plane` call `reconcile_unknown`) |
| `duplicate_effect` | The natural key already has an effect with the same figures; `details.effectRef` | no |
| `natural_key_conflict` | The natural key already has an effect with other figures or input (section 6 rule 5); `details.effectRef`, `details.mismatch` | no |
| `not_found` | A referenced reservation or bank account does not exist | no |
| `insufficient_stock` | A reserve line cannot be covered; `details.lineRefs`; nothing reserved | no |
| `unbalanced_journal` | Debits differ from credits, or a line has both or neither side | no |
| `engine_unavailable` | The engine could not be reached and nothing was started | yes, same key |

Every error carries `messageKey` (`bo.error.<code>`, bound to the code by the schema) and, where one field is at fault, `params.field`: a JSON Pointer into the input (`/lines/0/amount`), and `params` holds nothing else. The caller renders the user-facing text from that key in the user's language, Arabic first, from its own i18n catalogues. An error carries no free text: the engine side writes its own explanation to its internal log under the `auditId`, never into the response. Codes stay internal. `details` may hold only `effectRef`, `mismatch` (input field names from a closed list), `lineRefs`, `operationId` and `supported`, and the schema refuses any other key. No response names the engine: the vectors carry a list of forbidden names (`forbiddenInResponses`) and the engine side's test scans every string of every response of every vector against it, results included (refs and ids reach the storefront and the point of sale), as well as every error string and `details` value.

## 9. Faults simulated in the vectors
| Inject | Simulates | Expected behaviour |
|---|---|---|
| `lose_response` | The effect committed, the response was lost | caller sees no response; `get_outcome` gives the stored result |
| `drop_request` | The request never arrived | caller sees no response; `get_outcome` gives `not_found` |
| `commit_unknown` | The effect committed but the engine side lost track | `unknown`; reconciliation finds it |
| `fail_unknown` | The effect did not commit and the engine side lost track | `unknown`; reconciliation proves it absent |
| `unavailable` | The engine is down before anything starts | `engine_unavailable`, retryable, nothing stored |
| `pending_unknown` | The attempt is still in flight and the engine side lost track | `unknown`; it commits or aborts at the next `late_commit` |
| `late_commit` | Every in-flight attempt finishes now (applied to the step it is on) | a fenced attempt aborts; an unfenced one commits |
| `slow_commit` | The attempt is still running when the caller's transport times out | caller sees no response; retries and other keys for the same natural key get `in_progress` |
| `grace_elapsed` | `deadlineMs` plus the grace passed for every running attempt (applied to the step it is on) | each `in_progress` becomes `unknown` |
| `clock_advance` | Thirty minutes pass on the engine side's clock (applied to the step it is on) | expired holds are released by the engine side |

## 10. Conformance
An engine side conforms when every vector in `business-operations-conformance.json` passes with its own fault injection hooks. The vectors:

- BO-C-001 replay returns the stored result; BO-C-002 key with other input conflicts.
- BO-C-003 reserve is atomic; BO-C-004 a second key for the same hold is a duplicate; BO-C-005 release once, not found.
- BO-C-006 statement import records a result per line.
- BO-C-007 invoice submit needs the matching approval and digest; BO-C-008 agents, support and wrong services are refused.
- BO-C-009 payroll journal must balance, one side per line.
- BO-C-010 lost response: look up, never a new key; BO-C-011 lost request: not found, resend the same key.
- BO-C-012 unknown that committed: retries blocked until reconciliation finds it; BO-C-013 unknown that did not commit: proved absent, then runs once.
- BO-C-014 engine unavailable stores nothing; BO-C-015 a provider payment is recorded once.
- BO-C-019 a late commit after `not_applied` is fenced off; BO-C-020 a late commit before reconciliation is found by it.
- BO-C-021 lookups need the target write's service; BO-C-022 an unknown import holds its bank lines; BO-C-023 unique line refs, payments above zero.
- BO-C-024 an unserved tenant is refused and nothing is stored; BO-C-025 the same keys in two tenants are two effects; BO-C-026 another tenant's lookup or reconciliation sees nothing and settles nothing; BO-C-027 reservations and approvals do not cross tenants.
- BO-C-028 a support principal without a grant or a user without roles fails closed; BO-C-029 a payment redelivered with other figures is a conflict; BO-C-030 a bank line with another amount or currency is a conflict item, a new line in another currency is rejected.
- BO-C-031 a running attempt answers `in_progress`, then its result; BO-C-032 past deadline and grace it turns unknown and is reconciled; BO-C-033 hold expiry window, owner-only release, engine-side expiry; BO-C-034 unknown bank account, payroll digest mismatch, roles in input.
- BO-C-035 the digest is recomputed from the lines or the held draft; BO-C-036 a hold's natural key with other lines conflicts and stays bound after expiry.
- BO-C-037 the digest is RFC 8785 canonical; BO-C-038 invalid input from a served tenant is audited in its store; BO-C-039 calendar-invalid dates and timestamps; BO-C-040 no draft held is `approval_required`; BO-C-041 a support grant must be active, for this tenant and cover the lookup.
- BO-C-042 reconciling a statement import settles only the lost attempt's own lines under its own key, and a running import holds its bank lines; BO-C-043 roles are checked against identity and the tenant's role map, deny by default, and the gateway never writes as `system`; BO-C-044 minor-unit digits and minimal quantities, nothing rounded; BO-C-045 a refusal stores nothing under the key, and a fulfilled release frees the hold.
- BO-C-046 values below one are valid, zero is not a payment, and a payment redelivered with another invoice is a conflict; BO-C-047 numbers in the digested draft are exact integers only; BO-C-048 a hold's natural key is per calling service; BO-C-049 untrusted text with a separator or a tag character is refused.
- BO-C-016 no generic or batch write, no tenant in input, no missing key; BO-C-017 other contract minor refused; BO-C-018 reconciling a settled or unseen key changes nothing.

## 11. Open questions (UNVERIFIED)
1. Statement lines without a bank transaction id: which fingerprint (date, amount, reference, occurrence) is safe against both duplicates and false merges.
2. Retention of keys and results (proposed 30 days) against the longest retry window of any connector.
3. Whether `reserve_stock` needs partial reservation for point-of-sale use; 0.1.0 is all or nothing.
4. Whether the engine can hold the idempotency record, the natural-key constraint and the reconciliation fence in the same transaction as the effect for every operation; the partner's engine-side row must show this, with a concurrency test, before any money operation goes live.
5. Line limits and deadlines (section 5) once measured, with the 24-hour maximum hold and the 30-second grace (section 7).
6. Per-role checks for user callers (4.2): the vectors check a fixture role map and fixture role assignments; the engine side must prove, with its own test against the tenant's applied roles and identity's assignments, that a role the user does not hold, or one that does not grant the operation, is refused. This is a go-live condition (ADR-0089). The approval store's own rules (approver is not the requester) belong to the approval store.
7. Tenant isolation in the real store (4.3): the engine-side row must show it with its own test. This is a go-live condition (ADR-0089).
8. Whether a service other than `reconciliation_job` and `control_plane` may read, through `get_outcome`, a record another service wrote. In 0.1.0 idempotency records are per tenant, so a channel that knows another channel's key (a random UUID or ULID) can read its stored result; scoping records by service would hide them from reconciliation, and bank lines must stay tenant-wide because two services may import the same statement.
