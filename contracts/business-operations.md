# Business operations

Version: 0.1.0
Status: draft
Owner: eldon
Plan IDs: DSC-027 (this contract and its conformance vectors), PLT-038 (record-owner table and reconciliation on fixtures), WEB-046 (storefront stock reservation on fixtures); the engine side is the partner's (no plan row yet)

The narrow interface the platform uses to make business transactions on a tenant's engine: reserve and release stock, import a bank statement, submit an approved invoice, post a payroll journal, record a payment. It is separate from the [engine adapter](engine-adapter.md), which changes configuration only (ADR-0076 (`docs/decisions/ADR-0076-phase-1-module-scope.md`, merged in PR 392) item 6). Decision: [ADR-0089](../docs/decisions/ADR-0089-business-operations-contract.md).

## 1. Scope
In scope for 0.1.0: the six writes and two lookups in section 5, their idempotency, their outcomes (including the unknown outcome) and the conformance vectors.

Out of scope: how the engine computes anything. The engine stays the only calculation authority for ledger, stock and valuation (ADR-0031, ADR-0076 item 7). Payroll figures come from the market's payroll calculator, never from a model. Tax and e-invoice submission to a tax authority are not here: `submit_approved_invoice` makes a draft final inside the engine; clearance or reporting goes through the approved e-invoicing path (ADR-0076 item 21). Batch reads, record events (the outbox, PLT-038) and the engine-side implementation are later work.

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
3. **Tenant and caller from context only.** `context` is stamped by the internal gateway. No input carries a tenant, user or role.
4. **Permission-checked.** The calling service and the kind of principal it acts for are checked against section 4.2. Agents never run a business write in 0.1.0; they draft, humans approve.
5. **Exactly one effect per intent.** An idempotency key and a natural key (section 6) both stop a second effect.
6. **Unknown is a real outcome.** A timeout after a submission may have committed. It is reconciled before any retry (section 7, ADR-0076 item 7).
7. **Fail closed.** Unknown version, schema failure, missing approval, lookup error: refuse, change nothing, record an audit id.
8. **Amounts are decimal strings.** Never floats. The contract checks shape and balance only; it computes no tax, price or payroll figure.

## 4. Call model
### 4.1 Envelope
Request: `{"context": {...}, "operation": "<name>", "input": {...}}`. Response: `{"ok": true, "result": {...}, "auditId": "aud_...", "replayed": false}` or `{"ok": false, "error": {...}, "auditId": "aud_..."}`. Transport is not fixed (internal HTTP or RPC on the private network); the JSON shapes are.

`context`: `contractVersion`, `requestId` (ULID), `correlationId`, `tenantId`, `caller.service`, `caller.onBehalfOf` (`kind` user, agent, support or system; `id`; `roleIds`; `supportGrantId`), `deadlineMs`. Version rule as in the engine adapter: major and minor must match while the major is 0, else `unsupported_contract_version` with `details.supported`.

### 4.2 Authorisation
The service is authenticated by the gateway (mechanism shared with the engine adapter, its open question 16.3). Then:

| Operation | Allowed `caller.service` | Allowed `onBehalfOf.kind` | Approval |
|---|---|---|---|
| reserve_stock, release_stock | storefront, operate_gateway, pos_connector | user, system | none |
| import_bank_statement | banking_connector, operate_gateway | user, system | none |
| submit_approved_invoice | operate_gateway | user, system | `approvalId` for this invoice and this digest |
| post_payroll_journal | payroll_service | user, system | `approvalId` for this run and this digest |
| record_payment | payments_connector | system | none (the provider's fact, ADR-0076 item 7) |
| get_outcome | a service allowed the target write, or reconciliation_job, control_plane | user, system, support | none |
| reconcile_unknown | reconciliation_job, control_plane | user, system | none |

A lookup names its target `operation`; a caller that may not make that write (for example the storefront asking about a payroll journal) gets `permission_denied`. `agent` and `support` are refused for every write with `permission_denied`. A user's `roleIds` are checked by the engine side against the tenant's applied roles for the business permission the operation needs (for example submit on invoices); the role-to-operation map is configuration, not this contract. Service names are proposed and UNVERIFIED until each service exists.

An approval matches when the approval store holds it as `approved`, its subject is the `invoiceRef` or `payrollRunRef` in the input, and its digest equals `expectedDigest` or `sourceDigest`. A draft changed after approval therefore fails with `approval_required`. Who may approve (and that the approver is not the requester) is the approval store's rule, not this contract's.

## 5. Operations
Every write needs `idempotencyKey`. Inputs are in the schema (`$defs.input_<operation>`).

| Operation | Input (beyond the key) | Natural key | Result | Atomic |
|---|---|---|---|---|
| `reserve_stock` | `holdRef`, `expiresAt`, 1 to 200 `lines` (`lineRef`, `itemRef`, `locationRef`, `quantity`, `unit`) | `holdRef` | `reservationId`, `expiresAt` | yes: one short line refuses the call with `insufficient_stock` and `details.lineRefs` |
| `release_stock` | `reservationId`, `reason` | `reservationId` | the released reservation | yes |
| `import_bank_statement` | `bankAccountRef`, `statementRef`, `fileDigest`, 1 to 1000 `lines` (`lineRef`, `bankTransactionId`, dates, signed `amount`, `currency`) | per line: `bankAccountRef` + `bankTransactionId` | `items`: one per line, `imported` (with `effectRef`), `duplicate` or `rejected` (with `reason`) | per item; a call with every line duplicate or rejected still completes |
| `submit_approved_invoice` | `invoiceRef`, `approvalId`, `expectedDigest` | `invoiceRef` | the final invoice ref | yes |
| `post_payroll_journal` | `payrollRunRef`, `approvalId`, `sourceDigest`, `postingDate`, `currency`, 2 to 2000 `lines` (`accountRef`, `debit`, `credit`) | `payrollRunRef` | the journal ref | yes: debits must equal credits and every line has exactly one side above zero, else `unbalanced_journal` |
| `record_payment` | `providerRef`, `providerPaymentId`, `partyRef`, `amount`, `currency`, `receivedAt`, optional `invoiceRef` | `providerRef` + `providerPaymentId` | the payment ref | yes |
| `get_outcome` | `operation` | - | the stored result (`replayed: true`), or `status: not_found` | read only |
| `reconcile_unknown` | `operation`, `reason` | - | the reconciled result (section 7) | yes |

`lineRef` is unique within a call, else `invalid_request` (JSON Schema cannot state uniqueness by key, so the engine side checks it). A payment `amount` is above zero. Limits (200, 1000, 2000 lines) are first guesses, UNVERIFIED until profiled on the engine. `bankTransactionId` is required in 0.1.0; banks that give no transaction id need a fingerprint rule first (open question, section 11).

## 6. Idempotency and natural keys
1. The caller picks one key per intended effect (UUID or ULID) and keeps it across every retry of that effect. A new key means a new intent.
2. The engine side binds the key, per tenant, to the operation and the input hash: SHA-256 over the canonical JSON (RFC 8785; plain sorted-key JSON is equivalent here because every number is a string) of `{"operation", "input"}` with `idempotencyKey` left out.
3. The same key and input returns the stored result with `replayed: true` and changes nothing; while that outcome is `unknown` it returns `reconcile_required` instead. The same key with another operation or input is `idempotency_conflict`, also after a `not_applied` outcome.
4. A key is stored only once the operation record exists (the call passed validation, version, permission and approval checks). Refusals before that store nothing, so the caller may fix the input and resend under the same key.
5. Natural keys (section 5) are the second guard. The engine side MUST enforce each natural key atomically in the effect's own transaction (a unique constraint or an equivalent lock), never by a check before the write, so two concurrent calls with different keys cannot both commit. The sequential vectors cannot prove this; the engine-side row needs its own concurrency test. a new key for an effect that already exists is `duplicate_effect` with `details.effectRef`, never a second effect. A natural key held by an unknown outcome is `reconcile_required`; for a statement import the unknown outcome also holds every bank line it carried, so another statement with an overlapping line is refused the same way. Bank lines that already exist come back as `duplicate` items instead.
6. Keys and results are kept at least as long as any caller may retry: proposed 30 days, UNVERIFIED.

## 7. Outcomes and the unknown outcome
Result `status`:

| Status | Meaning | What the caller does |
|---|---|---|
| completed | The effect exists; `effectRefs` name it | nothing more |
| unknown | The engine side cannot tell whether the effect committed; key and natural key are blocked | call `reconcile_unknown`; never retry before it settles |
| not_applied | Reconciliation proved no effect exists | the same key with the same input may be sent again; it then runs once |
| in_progress | The first attempt is still running | wait, then `get_outcome` |
| not_found | A lookup found no record for that key and operation | the request never arrived: send it again with the same key |

Caller rules (ADR-0076 item 7: a timeout after submitting is an unknown outcome, reconciled before any retry):
1. After a transport failure or a passed deadline, the caller treats the call as unknown and calls `get_outcome` with the same key. It never retries under a new key.
2. `not_found`: send again with the same key. `completed`: done. `in_progress`: wait. `unknown`: `reconcile_unknown`.
3. The only errors a caller may retry blind are `retryable: true` ones (`engine_unavailable`, `in_progress`), always with the same key.

Engine-side rules:
1. `engine_unavailable` is returned only when nothing was started; nothing is stored under the key.
2. When the engine side loses track of a commit, it stores `unknown` and returns it; it never guesses `completed` or `not_applied`.
3. `reconcile_unknown` looks for the effect by its natural key in the engine's own records: found gives `completed` with its `effectRefs`; proved absent gives `not_applied` and frees the key and the natural key. Before it answers `not_applied` it writes a fence on the lost attempt's `operationId`, in the same transaction as the lookup; the attempt's own commit checks that fence and aborts when it is set. So an attempt that was still in flight can never commit after reconciliation called it absent, and the resend runs exactly once. When it can decide neither, the outcome stays `unknown` and a human is alerted (PLT-038 owns the alert and the aged-discrepancy report). Reconciling a settled key returns its stored result and changes nothing.
4. Every result is written in the same engine transaction as the effect; events go through an outbox in that transaction (ADR-0076 item 7; event names are left to PLT-038 and `events.md`).

## 8. Errors
| Code | When | Retryable |
|---|---|---|
| `invalid_request` | Schema failure, unknown operation (including any generic or batch write), tenant or roles in input | no |
| `unsupported_contract_version` | Contract major or minor differs | no |
| `permission_denied` | Service or principal kind not allowed (4.2) | no |
| `approval_required` | No matching approval for this subject and digest | no |
| `idempotency_conflict` | Key reused with another operation or input | no |
| `in_progress` | The first attempt under this key still runs | yes, same key |
| `reconcile_required` | The key or the natural key has an unknown outcome | no: call `reconcile_unknown` |
| `duplicate_effect` | The natural key already has an effect; `details.effectRef` | no |
| `not_found` | A referenced reservation or bank account does not exist | no |
| `insufficient_stock` | A reserve line cannot be covered; `details.lineRefs`; nothing reserved | no |
| `unbalanced_journal` | Debits differ from credits, or a line has both or neither side | no |
| `engine_unavailable` | The engine could not be reached and nothing was started | yes, same key |

Messages are plain and name the field and the fix; codes stay internal. No message names the engine.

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
- BO-C-016 no generic or batch write, no tenant in input, no missing key; BO-C-017 other contract minor refused; BO-C-018 reconciling a settled or unseen key changes nothing.

## 11. Open questions (UNVERIFIED)
1. Statement lines without a bank transaction id: which fingerprint (date, amount, reference, occurrence) is safe against both duplicates and false merges.
2. Retention of keys and results (proposed 30 days) against the longest retry window of any connector.
3. Whether `reserve_stock` needs partial reservation for point-of-sale use; 0.1.0 is all or nothing.
4. Whether the engine can hold the idempotency record, the natural-key constraint and the reconciliation fence in the same transaction as the effect for every operation; the partner's engine-side row must show this, with a concurrency test, before any money operation goes live.
6. Per-role checks for user callers (4.2) and the approval store's own rules (approver is not the requester) are not in these vectors; they belong to the engine side and the approval store.
5. Line limits and deadlines (section 5) once measured.
