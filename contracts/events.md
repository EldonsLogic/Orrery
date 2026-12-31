# Event stream

Version: 0.13.0
Status: draft
Owner: eldon

Changelog: 0.2.0 adds the proposed `payment.*` types (ADR-0077, PR #393). 0.3.0 adds the messaging types `message.*`, `consent.*` and `meter.message_sent` (ADR-0078, DSC-022); additive, follows 0.2.0. 0.4.0 adds the chat, memory audit and `component_request.*` types and the `amended_from_id` relationship (ADR-0084, PLT-036); additive, follows 0.3.0. 0.5.0 adds the `data.report_read` audit type (ADR-0126, OPR-046); additive, inside the already reserved `data` domain, so no record type and no existing field changed. 0.6.0 adds `message.withdrawn` and the channel `instagram` on the message and meter types ([ADR-0149](../docs/decisions/ADR-0149-messaging-0-3-0-instagram-and-withdrawn-messages.md), WEB-035); additive. 0.10.0 adds `posting_date` on `document.issued` ([ADR-0172](../docs/decisions/ADR-0172-a-figure-counts-by-the-booking-date.md), OPR-008), required; see below (0.6.0 is PR #1006, 0.8.0 is PR #1097; 0.7.0 was kept for PR #1090 and 0.9.0 for PR #1098, and both stay unused). 0.11.0 adds `agent.notice_sent` and the optional field `change` of `agent.schedule_change_refused` ([ADR-0169](../docs/decisions/ADR-0169-what-people-are-told-about-a-scheduled-agent.md), OPR-013, PR #1098, instead of 0.9.0); additive. 0.12.0 adds the audit type `country_pack.pin_changed` ([ADR-0166](../docs/decisions/ADR-0166-pin-change-event-and-one-way-back.md), CMP-047); additive, follows 0.11.0.

Contract 4. What happened in a tenant, in a form that agents, the audit trail and metering can all consume. Events are facts, append-only, ordered per tenant. Business records live in the engine; events describe changes to them and everything the platform did.

0.2.0 changes (additive, [ADR-0064](../docs/decisions/ADR-0064-scheduled-agent-authority-and-budgets.md), Q-597): scheduled-agent audit types `agent.schedule_*`, `agent.run_refused`, and the platform clock types `agent.scheduler_*`. All of them are verbs inside the `agent` domain, which is already reserved on main, so no entity name collides and no existing type or field changed. (Earlier drafts reserved new domains: `schedule` and `scheduler`, then `agent_schedule` and `platform_scheduler`. All four are valid entity ids, so reserving them changed how existing `<entity>.*` record types resolve; both were withdrawn after review of PR #286.)

0.4.0 changes (additive, follows the 0.3.0 messaging types, [ADR-0084](../docs/decisions/ADR-0084-gov-075-contract-minor-versions.md), PLT-036): `chat.message_*` and `chat.rate_limited`, the memory audit types, the tenant `component_request.*` audit types and the `amended_from_id` relationship (section 3 below).

0.8.0 changes (additive, [ADR-0167](../docs/decisions/ADR-0167-one-store-for-scheduled-agents.md), OPR-013): the audit type `agent.spend_window_reset`, a verb inside the reserved `agent` domain, and two optional fields of `agent.schedule_change_refused`, `owner_id` and `audit_ref`, for a reset that did not happen; nothing else changed. (0.6.0 belongs to PR #1006 and 0.7.0 to PR #1090.)

0.10.0 changes ([ADR-0172](../docs/decisions/ADR-0172-a-figure-counts-by-the-booking-date.md), OPR-008): `document.issued` carries `posting_date`, the day the books use for the document. It is required and must be a real calendar day of the years 2000 to 2099, in every `data_class`; an event without it is refused (`EVS-DATA-001`). `schema_version` stays 1, because nothing has ever written this type: no stored event and no producer changes. The date is asked for at the door because nothing repairs it later: the figures do not follow `causation_id`, so one undated document would stop them for good. In financial data a date is still taken for a phone number everywhere else, also under this name in another type. Example: `examples/event-document-issued.json`.

0.11.0 changes (additive, [ADR-0169](../docs/decisions/ADR-0169-what-people-are-told-about-a-scheduled-agent.md), OPR-013): the audit type `agent.notice_sent`, a verb inside the reserved `agent` domain, and the optional field `change` of `agent.schedule_change_refused`: the type of the record that the change would have had ([ADR-0173](../docs/decisions/ADR-0173-the-process-that-runs-scheduled-agents.md) item 9); no existing type or field changed. (0.9.0 was kept for this change and is not used: 0.10.0 came first.)

0.12.0 changes (additive, [ADR-0166](../docs/decisions/ADR-0166-pin-change-event-and-one-way-back.md), CMP-047): the audit type `country_pack.pin_changed`. One exact type and no reserved domain, so an entity named `country_pack` keeps its record types, and no existing type or field changed.

0.13.0 changes (additive, dated addition in [ADR-0054](../docs/decisions/ADR-0054-model-call-contract.md) item 12, PLT-011): two optional fields of `meter.ai_usage`, `estimate` and `hold_id`, and the rule which of two events of one charge counts (section 3, "Which AI usage counts"). `schema_version` stays 1; an event without them stays valid. The mark: Eldon: "Yes, mark it (Recommended)" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8260880749)); the partner: "A for all cards as recommended" ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8258661285)). `hold_id` was added with it, because without a link a charge with an estimate and a real cost would be counted twice. Open: the partner was asked on 2026-12-31 about `hold_id` and about the wider meaning of the mark, and has not answered yet ([#950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8261028816)). The gateway writes neither field yet (PLT-011).

## 1. Envelope
Every event is one JSON object:

```json
{
  "event_id": "01J8ZK3...ULID",
  "type": "sales_order.transitioned",
  "schema_version": 1,
  "occurred_at": "2026-01-01T09:30:00Z",
  "recorded_at": "2026-01-01T09:30:00Z",
  "tenant_id": "t_abc",
  "sequence": 10234,
  "actor": {"kind": "user|agent|system|support", "id": "u_123", "role_ids": ["sales_rep"], "on_behalf_of": null},
  "source": {"service": "operate", "component": "core.sales_order@0.1.3", "blueprint_revision": 12},
  "correlation_id": "chat_turn_8841",
  "causation_id": "01J8ZK2...",
  "subject": {"entity": "sales_order", "id": "SO-00017"},
  "data": {},
  "data_class": "business|personal|financial|operational",
  "trace": {"model_id": null, "prompt_version": null, "tool": "sales_order.transition", "audit_id": "aud_..."}
}
```

### Required fields
`event_id`, `type`, `schema_version`, `occurred_at`, `tenant_id`, `sequence`, `actor`, `source.service`, `correlation_id`, `data`, `data_class`. `subject` is required for record events. `trace` is required when an AI model took part.

### Rules
- `event_id` is a ULID, globally unique; consumers de-duplicate on it (delivery is at-least-once).
- `sequence` is monotonic per tenant. Gaps are an alert.
- `tenant_id` is set by the platform from the authenticated context, never by the producer's payload. No event may mention more than one tenant.
- `data` carries ids and changed values, not whole records, and respects redaction: personal data classes are minimised and, for model-bound consumers, redacted ([ai-layer](../docs/architecture/ai-layer.md)).
- Events are immutable. A correction is a new event with `causation_id` pointing at the original.
- Retention: audit-class events kept for the legal minimum (UNVERIFIED, to be set by [docs/legal](../docs/legal/)); operational events shorter. Tenant export includes the tenant's events.

## 2. Versioning
- `type` names are stable. `schema_version` is an integer per type.
- Additive fields do not bump it. Removing or re-typing a field bumps it and producers emit both versions for one overlap period.
- Consumers ignore unknown fields. Unknown types are stored and skipped, never fatal.
- The registry of types and their JSON Schemas lives under `contracts/events/` (created when the first consumer needs it; empty until gate G1).

## 3. Event types
Naming `<domain>.<past_tense_verb>`.

### Record events (engine facts, emitted by the engine adapter)
`<entity>.created`, `<entity>.updated`, `<entity>.submitted`, `<entity>.cancelled`, `<entity>.transitioned` (data: from, to, transition_id), `<entity>.deleted`, `approval.requested`, `approval.decided` (data: decision, approver, comment), `document.issued` (invoice, with e-invoicing status and, required since 0.10.0, `posting_date`, the calendar day the books use, on which every figure counts it), `document.rejected_by_authority`.

### Audit events (security and governance)
| Type | When |
|---|---|
| `auth.signed_in`, `auth.sign_in_failed`, `auth.mfa_challenged` | Identity |
| `permission.denied` | Tool or UI check failed |
| `role.assigned`, `role.revoked` | Role changes |
| `tool.called` | Every tool call; data per [tool-api.md](tool-api.md) section 8 |
| `blueprint.change_proposed`, `blueprint.change_approved`, `blueprint.applied`, `blueprint.apply_failed`, `blueprint.rolled_back` | Change path |
| `branding.changed`, `branding.asset_uploaded`, `branding.asset_rejected` | Theming |
| `build.state_changed` (+ `build.review_passed`, `build.review_rejected`, `build.live`, see [build-states.md](build-states.md)) | Build lifecycle |
| `support.access_requested`, `support.access_granted`, `support.access_ended`, `support.action_taken` | Just-in-time support access, always with reason and expiry |
| `data.exported`, `data.deleted`, `tenant.state_changed` | Tenant lifecycle |
| `data.report_read` | Report and department read routes ([report-routes.md](report-routes.md) section 7, [ADR-0126](../docs/decisions/ADR-0126-report-and-department-read-routes.md), 0.5.0): one per call with a verified session; closed data `route`, `target_id`, `period`, `as_of`, `outcome`, `code`, `row_count`, `correlation_id`; never a figure, label, title or record value; `data_class: operational` |
| `country_pack.pin_changed` | A company's country pack version changed ([ADR-0166](../docs/decisions/ADR-0166-pin-change-event-and-one-way-back.md), 0.12.0): one per change, written in the same transaction as the pin (or as the registry row, when a draft is removed); closed data `country`, `pack_id`, `from_version` (null when the company had no version; a first signed version after a draft names the version of the draft), `to_version` (null for `removed`), `source` (`store` or `repo`), `change_kind` (`initial`, `upgrade`, `republish`, `rollback`, `removed`), `pin_seq`, `site_class`; for a signed version (`store`) also `content_digest`, `publish_id`, `index_seq`, `kid` (the key that signed its publish record), `urgent` (this version was published as an urgent change) and `follow_up_open`; for a `rollback` also `approval_ref` and `emergency` (without a schedule); never a staff id, reason or sign-in; the trace holds the change's audit id; `data_class: operational`. A repeated delivery has the same `event_id`; `pin_seq` is no key, because `removed` repeats the number of the draft |
| `agent.schedule_created`, `agent.schedule_updated` (data: changed field names), `agent.schedule_disabled`, `agent.schedule_suspended` (data: reason `owner_permission_lost`, `budget_exhausted` or `repeated_failures`), `agent.schedule_resumed`, `agent.schedule_change_refused` (data: code, and `change`: the type of the change that did not happen, for example `agent.schedule_disabled`; with code `audit_unavailable` a record of that change just before it was written too late and does not hold; also for a window reset, then with `owner_id` and `audit_ref`) | Scheduled agents (OPR-013, ADR-0064): every schedule change and refused change, with actor, owner, on-behalf-of user, version, role, tools and caps; never tool args or model text |
| `agent.spend_window_reset` | Our support shortened the time over which one owner's scheduled agents add up their spend ([ADR-0167](../docs/decisions/ADR-0167-one-store-for-scheduled-agents.md), 0.8.0): written before it is done; closed data `owner_id`, `audit_ref` (names the record in our own audit that says who did it and why; never a staff id here), `window_before_s`, `window_after_s`, `at` (the time in seconds); no amount; when the reset then fails, `agent.schedule_change_refused` follows with the same `owner_id` and `audit_ref`, in the same form; `data_class: operational` |
| `agent.notice_sent` | People were told how a scheduled run ended or that an agent was paused ([ADR-0169](../docs/decisions/ADR-0169-what-people-are-told-about-a-scheduled-agent.md), 0.11.0); the notification list shows it to the people it names, and it is the audit of that; closed data `notice_id` (the same notice can come twice, also with another `kind`: keep the latest), `schedule_id`, `owner_id`, `kind` (`run_done`, `run_drafts`, `run_failed`, `run_capped`, `run_off`, `run_not_allowed`, `run_not_in_country`, `run_cost_unknown`, `paused_permission`, `paused_budget`, `paused_failures`), `drafts` (how many wait for a decision), `recipients` (user ids), `at` (when it happened); never an amount, a name or a text; `data_class: operational` |

### Agent events
`agent.run_started`, `agent.tool_proposed`, `agent.run_completed`, `agent.run_failed`, `agent.run_refused` (a due scheduled run not started: data code such as `overlap`, `roles_unavailable`, `owner_permission_lost`), `agent.budget_exceeded`, `agent.output_flagged` (injection or policy filter hit), `chat.turn_completed` (data: mode discover/ask/act/change, latency, token counts, no content), `chat.message_received` and `chat.message_sent` (data: `text_sha256` and `text_len`, plus ids and locale; never the body), `chat.rate_limited` (data: kind, reason, `retry_after_s`; first refusal per key only), `memory.written`, `memory.expired`, `memory.read`, `memory.listed`, `memory.confirmed`, `memory.deleted`, `memory.erased`, `memory.tenant_erased`, `memory.write_quarantined` (memory events carry ids, counts and reason codes, never memory content; every memory action is an event, 0.4.0, Q-262, Q-390), the tenant memory admin and purge audit types `memory.admin_listed`, `memory.admin_revealed`, `memory.admin_reveal_limited`, `memory.purge_halted`, `memory.purge_override`, `memory.purge_override_used` (a count, a page-truncated flag and a purge-halt reason code only; the reveal and override types are not emitted until OPR-022 part (a); 0.4.0, Q-845), `memory.store_clock_missing` (platform-level startup notice, no data; 0.4.0, Q-845), `eval.regression_detected` (platform-level, not tenant).

### Component request events (0.4.0, Q-424)
Tenant-scoped audit events for the component-request lifecycle (the platform-level `component.request_created` and `component.request_reviewed` below stay for the library queue). Data carries the request id, the record digest and reason codes, never request text.
| Type | When |
|---|---|
| `component_request.created` | A gap analysis stored a request |
| `component_request.approved`, `component_request.rejected` | Approved: the second of two different approvers, one of them a founder, approved (the approval record is re-verified by digest before use). Rejected: one reviewer refused it |
| `component_request.superseded` | A later gap-analysis run found the component in the library; data field `superseded_by` is the component id and version. Nobody edits the record |

### Amendment relationship (0.4.0, Q-308)
There is no `amended` type. The replacement of a cancelled record is `<entity>.created` with the data field `amended_from_id` set to the cancelled record's surrogate subject id (`rec_` plus a ULID). It is never an engine record name (ADR-0016). The mapping from engine record to surrogate id stays internal to the adapter.

### Messaging events (0.3.0, additive, follows the 0.2.0 payment types; [connector-messaging](connector-messaging.md), ADR-0078)
No message body, phone number or handle in any of them: `contentHash` and opaque refs only, in closed data objects (an unknown field is refused). `data_class: personal`, `kind: record` (subject: the conversation or the consent record). Hashes are bare 64-character hex. The `message` and `consent` domains are reserved: record events of an engine entity never use them. Data schemas: `services/blueprint/events/schemas/data.message.schema.json`.
| Type | Data |
|---|---|
| `message.received` | message_id, conversation_id, channel, channel_account_ref, provider_event_id, content_hash, verification, flags, tainted |
| `message.send_requested` | message_id, conversation_id, channel, channel_account_ref, country, mode, template_id, category, language, origin, sent_by, drafted_by, confirmation_id, payload_hash, tainted, sandbox, risk_class, consent_ref, approval_id, batch_id; for auto-replies inbound_message_id, auto_reply_policy_ref, approved_text_id, classified_intent, confidence, confidence_threshold |
| `message.status_changed` | message_id, channel, channel_account_ref, provider status (`accepted` to `expired`), error_code, cost_micro_usd, provider_event_id, dedup_key |
| `message.withdrawn` | since 0.6.0: message_id (as in `message.received`), provider_message_id, conversation_id, channel (`instagram`), channel_account_ref, dedup_key: the sender withdrew the message and the connector's record lost its words; a consumer that made its own copy from the text erases it. It may come more than once, with the same ids and `dedup_key` (after a crash, or when the provider repeats the deletion), and a repeat is treated as done; it can also be lost, so a consumer asks `is_withdrawn` before it uses a copy (connector-messaging section 13). When the withdrawal came before its message, none is sent: `message.received` is the only event, and the words went to nobody |
| `consent.recorded` | consent_id, supersedes, contact_ref, channel, country, purpose, captured_by, method, text_version, source_message_id (keyword opt-ins) |
| `consent.revoked` | consent_id, supersedes (null for a first-record STOP), contact_ref, channel, country, purpose, revoked_by, source_message_id (keyword STOP) |

### Metering events
Cheap, high-volume, aggregated by Part 5 into usage records.
| Type | Data |
|---|---|
| `meter.ai_usage` | model_id, tier, input_tokens, output_tokens, cached_tokens, cost_micro_usd, purpose (chat/agent/build/simulation), agent_id, cache_hit (optional boolean, true only on a model-call response-cache hit; absent means not a hit), estimate (since 0.13.0: optional, `true` or absent, never `false`), hold_id (since 0.13.0: the budget hold of the charge, required beside `estimate`); see "Which AI usage counts" below |
| `meter.active_user` | user_id, day |
| `meter.storage` | bytes by class (records, files, backups) |
| `meter.documents_issued` | doc type, count (for e-invoicing volumes) |
| `meter.connector_run` | connector id, rows, bytes, tier |
| `meter.simulation_run` | records replayed, duration |
| `meter.message_sent` | channel, template category or `session`, country, provider, cost_micro_usd; once per message ([connector-messaging](connector-messaging.md) section 4) |

### Which AI usage counts (`meter.ai_usage`, 0.13.0)
- **`estimate: true`** means: the cost is the amount held for the call, because no usable usage came back from the provider. It stands on the event of every such charge:
  1. The request was sent and no reply came: a timeout, a broken connection, or an error that carries no usage. The gateway charges the hold at once.
  2. A reply came, but its usage cannot be read or priced. The gateway charges the hold at once and withholds the reply.
  3. The hold reached its time limit without an end, for example because the gateway stopped. The hold is charged then ([model-call](model-call.md) section 6 item 3).
- **`estimate` is absent** wherever the cost comes from the usage that the provider reported, also when the reply was withheld or came late.
- **What an estimate holds:** `cost_micro_usd` is the held cost, `input_tokens` the input amount and `output_tokens` the output limit that the hold was made with (together the tokens of the hold), `cached_tokens` 0. It is what was held, not a measurement.
- **`hold_id`** is the gateway's own id of the budget hold: an opaque text, new for each attempt of a call. Every event of a charge that had a hold carries it, also when the hold's record is gone by then. An event without a hold (a cache hit) has none.
- **The rule for a consumer:** of the events of one company with the same `hold_id`, count one. If one of them has no `estimate`, count that one; otherwise count the estimate with the lowest `event_id`. The order of arrival does not matter: a real event takes the place of an estimate that was counted before, with its own `occurred_at`, and an estimate that arrives after the real event is not counted. Repeats are dropped by `event_id` first, as always. An event without `hold_id` counts by itself.
- **Two estimates for one hold** can happen: the hold was charged at its time limit, and the gateway that was still waiting then records its timeout. Both hold the same amounts; the rule counts one.
- **A real cost after a timeout:** the same rule. Today the gateway stops waiting after a timeout and closes the hold at the held amount, so it sends no such event by itself. If the real usage becomes known later and is recorded as an event with that `hold_id`, that event counts and the estimate does not. A budget keeps the held amount until somebody corrects it.
- `hold_id` and not `causation_id` links the two, although a correction names its original there (section 1): the real event can be written first, and then there is no original to name.
- `correlation_id` does not link them: a run with several calls, and a call with several attempts, has one `correlation_id` and several charges.

### Payment events (proposed, [ADR-0077](../docs/decisions/ADR-0077-payments-connector-bring-your-own-gateway.md); additive, since 0.2.0)
Emitted by the payments gateway service only after webhook verification and a status re-read ([connector-payments.md](connector-payments.md) sections 5 and 6). `data_class: "financial"` (`operational` for the rejected-webhook audit); `subject` is the payment record. `data`: `payment_id`, `checkout_id`, `links` (invoices or orders; credit notes on refund events), `amount` (`minor` integer, ISO 4217 `currency`), `provider`, `environment` (`sandbox` or `live`), `gateway_payment_ref` (`<provider>:<id>`, optional only on the two checkout events and on `payment.expired`); never card data, payer names or gateway free text. The `payment` domain is reserved: record events of an engine entity never use it. Extra fields and allowed error codes per type: connector-payments section 6.
| Type | When |
|---|---|
| `payment.checkout_created`, `payment.checkout_cancelled` | A hosted checkout session was created, or cancelled because a newer one replaced it |
| `payment.authorised`, `payment.captured`, `payment.expired` | Verified status from the gateway |
| `payment.failed` | The gateway declined (`failure_code`); a mismatch is never a failure |
| `payment.held_unallocated` | Money captured that settles nothing: amount mismatch, over-collection or a cancelled order (`unallocated_reason`) |
| `payment.refund_requested`, `payment.refunded`, `payment.refund_failed` | R4 refund path, one `payment.refunded` per gateway refund id; also refunds made in the gateway dashboard and lost chargebacks (`origin`) |
| `payment.voided` | A void (R4 or made in the gateway dashboard, `origin`) |
| `payment.disputed` | A chargeback or dispute opened, won or lost; a person is alerted |
| `payment.webhook_rejected` | Audit: a webhook to a known endpoint failed verification (`endpoint_id`, `error_code`, no body, no payment fields) |
| `payment.reconciliation_mismatch` | A settlement line, a re-read with no money captured, or a re-read of a payment that is already settled, did not match (`error_code`) |

### Email events (proposed, [ADR-0081](../docs/decisions/ADR-0081-email-sending-connector.md); additive)
Emitted by the email connector only after webhook verification ([connector-email](connector-email.md) sections 5 and 12). No address, subject line, body, URL or provider diagnostic text: opaque refs and bare 64-character hex hashes only, in closed data objects. `data_class: personal` (`operational` for the rejected-webhook audit), `kind: record` with the send or suppression entry as subject. The `email` domain is reserved: record events of an engine entity never use it. Data schemas: `services/blueprint/events/schemas/data.email.schema.json`.
| Type | When |
|---|---|
| `email.send_requested` | A confirmed transactional or marketing send was submitted (purpose, mode, template with its pinned revision and hash, consent ref or batch, who sent, payload hash, tracking flags) |
| `email.delivered`, `email.opened` | Verified provider event; opens only where tracking is enabled and allowed |
| `email.clicked` | Verified click on a tracked link (`link_id`, never the URL) |
| `email.bounced` | Hard or soft bounce with the enhanced SMTP status; a hard bounce names its suppression entry |
| `email.complained`, `email.unsubscribed` | Spam complaint or unsubscribe (one-click, body link or provider); names the suppression entry and the consent revoke |
| `email.suppressed`, `email.suppression_lifted` | A suppression entry was added, or lifted by the contact's opt-in, a re-verified address or (manual entries only) a tenant user; a lift names `lift_basis` and `lifted_by` |
| `email.webhook_rejected` | Audit: a webhook to a known endpoint failed verification (`endpoint_id`, `error_code` `EML-001` only, no body); an unknown endpoint is a platform counter and an unknown type an audit record, neither an event |

### Platform events (no tenant data)
`component.published`, `component.deprecated`, `component.request_created`, `component.request_reviewed`, `engine.upgrade_canary_started`, `engine.upgrade_promoted`, `engine.upgrade_rolled_back`, and the scheduler's clock events `agent.scheduler_clock_fault` (a reading refused), `agent.scheduler_clock_gap` (a forward gap over 31 days, treated as a fresh start, or any forward step past an owner's spend window, where spend ages out), `agent.scheduler_clock_rebase` (the scheduler followed a consistently earlier clock) (data: `last_accepted`, the last accepted reading as a UTC timestamp, omitted before the first). These carry `tenant_id: "platform"`.

## 4. Consumers
| Consumer | Needs |
|---|---|
| Audit store (Part 5) | All audit and record events, immutable, searchable by tenant, actor, subject |
| Agents (Part 4) | Subscribed record events per tenant for triggers (for example `document.issued` for reminders) |
| Metering (Part 5) | `meter.*` events |
| Reuse metrics (Part 2) | `blueprint.*`, `build.*`, provenance counts, component usage |
| Observability | Operational events, error rates |
| Support console | Read-only view with just-in-time access, every read of tenant events is itself an event |

## 5. Security notes
- Events are tenant data: storage is per-tenant partitioned and encrypted with the tenant's key ([data.md](../docs/architecture/data.md)).
- The AI never reads raw events directly; it gets summaries through a tool, with scope applied.
- Anonymised pattern promotion (library learning) uses aggregates computed from `blueprint.*` and `build.*` events, never record events.
