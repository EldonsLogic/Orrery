# Email sending connector

Version: 0.1.0
Status: draft (ADR-0081 Proposed)
Owner: eldon

How a tenant sends email to its own customers (invoices and notices, and marketing campaigns) through **its own** email provider account. A specialisation of the [connector interface](connector-interface.md) (tier 1, `writes: true`). Objects: [connector-email.schema.json](connector-email.schema.json) (`kind` picks one of six); examples `examples/connector-email-*.json`, negative examples `examples/invalid/connector-email-*.json`, tests `tests/test_email_contracts.py`. Decision: [ADR-0081](../docs/decisions/ADR-0081-email-sending-connector.md). Consent follows the [messaging connector](https://github.com/EldonsLogic/Orrery/pull/394) model (DSC-022, section 6) with channel `email`, and connect follows the [payments connector](https://github.com/EldonsLogic/Orrery/pull/393) staged pattern (DSC-021). Neither contract is on main yet, so the rules this contract relies on are stated here in full (sections 3 and 6.1) and are normative here; when DSC-021 and DSC-022 merge, they must match these rules or this contract changes with them.

**Not Seshna's own mail.** Sign-in codes and platform notices to tenant staff use Seshna's notification service and secret S14. This contract is the tenant's mail to its customers; Seshna holds no sending account for it.

## 1. Ground rules
1. **Bring your own provider.** The tenant connects its own account. v1 models four providers whose webhook schemes were read in their docs (section 5): Amazon SES (`email.ses`), Postmark (`email.postmark`), SendGrid (`email.sendgrid`) and Mailgun (`email.mailgun`). Zoho ZeptoMail is named in ADR-0081 but **not enabled** in 0.1.0: its webhook signing was not found in its own docs (UNVERIFIED, Q-727); a capability naming it is refused (`EML-016`). That any provider serves or suits the four markets is UNVERIFIED, decided per adapter in DSC-026.
2. **No addresses in objects.** Recipients are a `contactRef` (single) or a `segmentRef` resolved by platform code at execution (batch); a reply-to address is a `replyToRef` (a reply-to mailbox the tenant has verified, resolved by platform code, `EML-014`). Addresses appear only as keyed hashes (`hmac-sha256:`, per-tenant key, section 7) in the suppression list. The model never chooses a recipient ([prompt-injection-defence](../docs/security/prompt-injection-defence.md) 5.1).
3. **Two purposes.** `transactional` (an invoice, credit note, statement, receipt or order confirmation tied to a `documentRef`) and `marketing`. They are separate purposes: a transactional send carries no consent ref, no tracking and no campaign content, and is never a batch. The validator checks that the template's category equals `purpose` (a transactional template of the same notice type), and that `documentRef` resolves to a real document of the tenant of that type whose party is `contactRef` (`EML-018`). Account notices with no document are not in 0.1.0: without a document they would be free-form mail outside consent; they come back only with a reviewed-template rule.
4. **Unknown keys are refused** everywhere (`additionalProperties: false`).

## 2. Capability declaration (`kind: capability`)
Per tenant and connection: `connectorId`, `connectorVersion`, `connectionRef`, `environment` (`sandbox` or `live`, fixed per connection), `siteClass` (a production site takes only `live`), `apiKeyRef` (S11) and `webhookSecretRef` (S13), two different refs whose tenant segment equals `tenantId` (`EML-014`), `suppressionApi` (the provider has a suppression API we sync to), `trackingSupport` (what the provider can do) and `trackingEnabled` (what this tenant turned on: both `false` by default, never more than `trackingSupport`; either `true` needs `trackingPolicyRef`, section 9), `rateLimit` (`maxPerSecond`, `maxPerDay`) and `warmup` (section 10), and `webhook` (`scheme`, `signedTimestamp`, `replayWindowSeconds`, `maxEventAgeHours` 24 to 168, `dedupRetentionHours` at least 168, default 192, `dedupStore: durable`). The schema pins one scheme per provider (section 5).

## 3. Connect and credentials (`kind: connect_request`)
Tool `email.connect_provider`, R4 (AP-EML-03 proposed, section 12), the same staged write-once pattern as the [payments connector](https://github.com/EldonsLogic/Orrery/pull/393) section 4.4 (DSC-021). The four steps below are normative here, whatever DSC-021's state:
1. **Stage.** The tenant Owner types the provider API key and the webhook secret (Mailgun signing key, Postmark basic-auth pair, SendGrid public key, or the SES topic ARN that the receiver pins) into write-only fields. Each value goes straight into a write-once staging slot (`.../email/staged/<stagedId>`); the service returns `stagedId` and `fingerprint` (`sha256:` over the value). The request object carries only those two per slot, never a value.
2. **Probe.** The email job calls the provider's account endpoint read-only with the staged key; `providerAccountRef` is copied from the probe, never typed. A failed probe, or a key whose mode differs from `environment`, refuses the connection.
3. **Ownership.** Only after the probe proves control does the service check that the provider account is not bound to another tenant (`EML-011`); a proven duplicate alerts platform security.
4. **Approve and apply.** The approval binds connection id and revision, provider, environment, probe id and each slot's staged id and fingerprint. At apply each slot must be unmodified and match its fingerprint (`EML-015`); the secrets then move to their live paths and the staging slots are deleted.

Rotation: Seshna cannot rotate a key it does not issue. The Owner creates a new key at the provider and reconnects (revision + 1). Reminder at 80 days; past 90 days marketing sends are refused until rotated. On suspected exposure the connection is disabled at once, with no grace period.

## 4. Sender domain (`kind: sender_domain`)
The tenant's sending domain is **its go-live item**, never a build item (`goLiveItem: true`). Platform code checks DNS and records `checks.spf`, `checks.dkim` and `checks.dmarc` (`record`, `policy`, `aligned`). `state: verified` requires SPF pass, DKIM pass, a DMARC record and alignment of the From domain with the SPF or DKIM domain (schema). A send whose sender domain is not verified, or whose `fromDomain` differs from it, is refused (`EML-003`). A dedicated subdomain for marketing (for example `news.example.com`) is recommended so campaign reputation does not hit the tenant's own mailbox domain.

Why these checks (external facts, access date 2026-11-27):
- Gmail: all senders need SPF or DKIM, TLS, valid forward and reverse DNS; senders of 5,000 or more messages a day to personal Gmail accounts need SPF and DKIM, a DMARC record (policy may be `none`) with the From domain aligned, one-click unsubscribe for marketing and subscribed mail plus a visible body link, and a spam rate below 0.30% (guidance: below 0.10%) ([Gmail sender guidelines](https://support.google.com/a/answer/81126)).
- Yahoo: bulk senders need SPF and DKIM, a DMARC policy of at least `p=none` that passes (relaxed alignment acceptable), a working one-click List-Unsubscribe for marketing (RFC 8058 POST "highly recommended") plus a body link, unsubscribes honoured within 2 days, and a spam rate below 0.3% ([Yahoo sender best practices](https://senders.yahooinc.com/best-practices/)).
Seshna applies the bulk-sender rules to every marketing send whatever the volume.

## 5. Webhooks (provider to Seshna; untrusted until verified)
One endpoint per connection, with an opaque endpoint id in the path; the tenant comes from that binding, then the verification below, never from body text. An unknown endpoint id is a 404 and a platform counter only, with no tenant event (`EML-002`). Verification runs before the body is parsed as data; a failure is 401, nothing is processed, and an `email.webhook_rejected` audit event records endpoint and code (`EML-001` only).

| Scheme | Provider | Verification (source, accessed 2026-11-27) | Replay |
|---|---|---|---|
| `sns_signature_v2` | Amazon SES via Amazon SNS | SES reports bounces and complaints by SNS topic or event publishing ([SES notifications](https://docs.aws.amazon.com/ses/latest/dg/monitor-sending-activity-using-notifications.html)). The receiver accepts SignatureVersion 2 (SHA256) only, fetches the signing certificate over HTTPS from an SNS URL, checks it was issued by SNS with a valid chain, and refuses an unexpected `TopicArn` ([SNS signature verification](https://docs.aws.amazon.com/sns/latest/dg/sns-verify-signature-of-message.html)). That the signed string includes a message timestamp is UNVERIFIED, so `signedTimestamp: false` | Dedup on the SNS message id |
| `basic_auth_ip_allowlist` | Postmark | Postmark states it does not support HMAC webhook signatures; it offers basic-auth credentials in the webhook URL and published sender IP ranges ([Postmark webhooks](https://postmarkapp.com/developer/webhooks/webhooks-overview)). The receiver needs both: the per-connection basic-auth pair (S13, compared in constant time) and a source IP in the published ranges. The body is not authenticated beyond that | Dedup on `MessageID` plus event type; Postmark retries 6 times over about 51 minutes |
| `ecdsa_signed_timestamp` | SendGrid | ECDSA signature in `X-Twilio-Email-Event-Webhook-Signature` over the `X-Twilio-Email-Event-Webhook-Timestamp` value followed by the raw body bytes, verified with the webhook's public key ([SendGrid webhook security](https://www.twilio.com/docs/sendgrid/for-developers/tracking-events/getting-started-event-webhook-security-features)) | Signed timestamp inside `replayWindowSeconds`, plus dedup on `sg_event_id` |
| `hmac_sha256_timestamp_token` | Mailgun | HMAC-SHA256 (hex) keyed with the account webhook signing key over `timestamp` then `token`; the docs say to cache seen tokens and reject a reuse ([Mailgun securing webhooks](https://documentation.mailgun.com/docs/mailgun/user-manual/webhooks/securing-webhooks)) | Token cache for `dedupRetentionHours`, signed timestamp inside `replayWindowSeconds` |

Then, for every scheme:
1. **Idempotent.** `dedupKey` is the hash of connector, connection and `providerEventId`; a repeat is acknowledged and dropped. Keys are kept durably for `dedupRetentionHours`; losing the store stops inbound processing (fail closed).
2. **Own send only.** An event is applied only if its `sendRef` is a send on the same connection (`EML-002` otherwise). The recipient address and `contactRef` come from Seshna's own send record for that send and recipient, never from the webhook body (Postmark bodies are not authenticated, and no provider body is trusted for who was mailed).
3. **Age.** An event whose `providerOccurredAt` (from the body) is older than `maxEventAgeHours`, or more than 300 seconds in the future, is dropped, alerted and audited, **except** `bounced`, `complained` and `unsubscribed`, which are applied past that age. But a complaint or unsubscribe whose `providerOccurredAt` predates the contact's latest granted consent for the same tenant, channel, country and purpose writes neither a consent revoke nor a suppression entry: it is dropped and audited. A late or replayed revoke (SES and Postmark carry no signed timestamp) never cancels a newer opt-in. A hard bounce is applied whatever its age.
4. **Unknown types fail closed**: acknowledged, dropped, alerted, audited, no object (`EML-013`). v1 types: `delivered`, `bounced` (`bounceType` `hard` or `soft`, with the enhanced `smtpStatus` code), `complained`, `unsubscribed`, `opened`, `clicked`.
5. **Content is untrusted.** Every `delivery_event` has `trust: "untrusted"` (L3). Bounce diagnostics, complaint reports (feedback-loop bodies) and click URLs are provider or recipient text: none is stored or passed to a model. Only the enumerated fields survive: `smtpStatus`, `linkId` (our link id, never the URL) and ids.
6. **Suppression before acknowledgement.** A hard bounce, complaint or unsubscribe writes its `suppression_entry` (and, for a complaint or unsubscribe, a consent revoke, section 6) before the webhook gets its 2xx. A store failure answers 5xx so the provider retries.

## 6. Consent (the DSC-022 model, stated here)
Marketing email needs a granted consent record of the [messaging connector](https://github.com/EldonsLogic/Orrery/pull/394) section 6 model (rules in 6.1), keyed by tenant, `contactRef`, channel `email`, `country` and purpose `marketing`: append-only, ordered by `recordedAt`, `supersedes` naming the latest record, and **only the contact's own opt-in lifts a contact's revoke**. A single marketing send names `consentRef`; a batch is checked per recipient at execution, and a recipient without a granted record is skipped and counted, never sent (`EML-004`). Channel `email` is not yet in DSC-022's channel enum: adding it is a one-value change to that schema, made by whichever of DSC-022 and DSC-025 merges second (Q-728). Mapping:
- One-click or body-link unsubscribe: a revoke with `revokedBy: contact_request`.
- Complaint (the recipient pressed "spam"): a revoke with `revokedBy: provider_block`.
Transactional mail needs no marketing consent; its basis is the tenant's contract with the customer (lawful basis per market UNVERIFIED, LEG-003).

### 6.1 Consent record (normative here)
Until DSC-022 is on main, these are the rules this contract relies on:
- A consent record is keyed by tenant, `contactRef`, channel, `country` and purpose (`marketing`, or `tracking` for section 9), and is `granted` or `revoked`.
- Records are append-only. The latest by `recordedAt` decides, and each new record's `supersedes` names the latest one.
- A grant records `capturedBy` (`contact`, or a tenant user for a lawful offline capture) and `capturedAt`. A revoke records `revokedBy` (`contact_request` or `provider_block`).
- Only the contact's own opt-in (`capturedBy: contact`, later than the revoke) lifts a revoke made by or for the contact. A tenant user can never do it.
- A revoke whose source event predates the latest grant is not written (section 5, item 3).

## 7. Suppression list (`kind: suppression_entry`)
Seshna's list is authoritative; the provider's list is synced (`providerSync`) where `suppressionApi` is true, and never trusted alone. For example SES suppresses only hard bounces and complaints on its account list, and Gmail sends SES no complaint data ([SES account-level suppression list](https://docs.aws.amazon.com/ses/latest/dg/sending-email-suppression-list.html), accessed 2026-11-27).
| Reason | Scope | When | Lifted by |
|---|---|---|---|
| `hard_bounce` | `all` | At once, from the verified event | `address_reverified` (a tenant user records a corrected, re-verified address) |
| `soft_bounce_repeated` | `all` | After 3 soft bounces in 72 hours (placeholder, Q-729) | `address_reverified` |
| `complaint` | `all` | At once | `contact_opt_in` only |
| `unsubscribe` | `marketing` | At once (RFC 8058 POST, body link, or provider event) | `contact_opt_in` only |
| `manual` | either | A tenant user adds it | A tenant user (`tenant_user`, manual entries only) |

Entries are append-only: a lift is a new entry with `state: lifted`, `supersedes` naming the active entry it lifts, `liftBasis` and `liftedBy`. The lift's `reason`, `scope` and `addressHash` must equal the superseded entry's (validator), so a lift cannot declare its own reason (for example `manual`) to escape the rule for a complaint. `liftBasis` is fixed by reason: `contact_opt_in` with a `ct_` lifter for complaint and unsubscribe, `address_reverified` with a `usr_` lifter for bounces, and `tenant_user` with a `usr_` lifter for `manual` only (schema). A complaint or unsubscribe lift must name `liftConsentRef` and `liftedBy` a contact id (`ct_`), never a tenant user (schema). **Same contact (validator):** a complaint or unsubscribe lift is valid only if the superseded entry's `contactRef` is not null, `liftedBy` names that same contact, and `liftConsentRef` resolves to a consent record of the same tenant and that same `contactRef` with status `granted`, channel `email`, purpose `marketing`, the contact's `country`, `capturedBy: contact`, `capturedAt` after the suppression's `createdAt`, and no later revoke; otherwise refuse (fail closed). An entry with `contactRef` null cannot be lifted by `contact_opt_in`. Another contact's opt-in, or a shared address, never lifts it. A send to a suppressed recipient is refused at execution (`EML-005`). Suppression entries are kept while the contact exists plus the audit minimum.

**Address-hash key.** `addressHash` is HMAC-SHA256 over the normalised address with a per-tenant key held in the secret store and readable only by that tenant's email job and suppression service. It is never in the Blueprint, events, logs or prompts. Its secret class is not yet in the [secrets-management](../docs/security/secrets-management.md) inventory: that is a follow-up row (proposed: a per-tenant lookup-hash key class, rotated yearly and on suspected exposure). Each entry names `addressHashKeyId`. Lookups check every key version still held. On rotation, entries with a `contactRef` are rehashed from the contact's address under the new key; entries without one keep their key version. A key version is destroyed only when no entry uses it.

## 8. Send request (`kind: send_request`)
Tool `email.send_transactional` (AP-EML-01 proposed) or `email.send_campaign` (AP-EML-02 proposed). Every send carries `idempotencyKey` (ULID, Tool API section 6), `connectionRef`, `senderDomainRef`, `fromLocalPart` and `fromDomain`, optional `replyToRef` (section 1.2), `purpose`, `mode` (`single` with `contactRef`, or `campaign_batch` with `batch`: `batchId`, `segmentRef`, `recipientCount`, `recipientSetHash`, recomputed at execution), `country`, `templateId` with `templateVersion` and `templateHash` (the sha256 of that immutable revision's canonical source for the language), `language` (`ar` or `en`), capped `params`, `tracking`, `sandbox` and `payloadHash` (sha256 of the canonical send (JSON per RFC 8785, JCS) without `payloadHash`, `confirmationId`, `approvalId` and `sentBy`; recomputed at confirmation and execution, a mismatch voids both, as in DSC-022).

**Template pinned.** The template revision is inside `payloadHash`, so the confirmation and the approval cover that exact content. At execution the service renders exactly that revision; if the stored revision's hash differs from `templateHash`, the send is refused and both are voided (`EML-017`). Editing a template makes a new revision, never a change to an approved one.

**Params.** Each value fills a labelled body slot of the template only, never a header (subject, From, Reply-To, List-Unsubscribe) or a link target. The schema refuses control characters (C0 including CR and LF, DEL, C1, U+2028, U+2029). Before the message is handed to the provider, the fully rendered message passes the [prompt-injection-defence](../docs/security/prompt-injection-defence.md) 5.3 output filter and the ADR-0016 engine-marker check, headers and attachment metadata included (`EML-009`).

**Who sends.** `origin` is `human` or `agent_draft`; both need `sentBy` (a `usr_` id) and `confirmationId` (the gesture over the rendering of `payloadHash`); an agent draft names `draftedBy` (`agt_`). There is no auto-send.

**Risk class: interim.** Every send reaches a person outside the tenant, so none is R1 (action-policy section 4). Until SEC accepts AP-EML rows, `riskClass` is `R3` (fail closed, Q-726). **Marketing** is R3 with `origin: human` and a required `approvalId` (never null), exactly as DSC-022's marketing templates: never agent-created, not even as a draft. Transactional sends may be agent-drafted; a human confirms each.

**Unsubscribe headers (marketing, required).** Per [RFC 8058](https://www.rfc-editor.org/rfc/rfc8058.html) (accessed 2026-11-27):
- `List-Unsubscribe` with one HTTPS URI `https://<host>/u/<opaque token>`. The request carries only the host (`headers.listUnsubscribeHost`); a mailto URI is optional (`listUnsubscribeMailto`).
- `List-Unsubscribe-Post: List-Unsubscribe=One-Click` (`headers.listUnsubscribePost`, const).
- Both headers covered by the DKIM signature and listed in its `h=` tag (`dkimSignsUnsubscribeHeaders: true`); without it receivers should not offer one-click.
- `bodyUnsubscribeLink: true`: a visible link in the body (Gmail and Yahoo, section 4). Missing or wrong: `EML-006`.

The token is random (at least 128 bits), minted per recipient at execution, one per send and recipient, and stored hashed only. It never appears in the send request, the audit record or an event, so a batch never shares one URL. The endpoint accepts an HTTPS POST whose body is `List-Unsubscribe=One-Click`, needs no cookie or login, **never redirects** (RFC 8058: a redirect can turn the POST into a GET), answers 200 and applies the unsubscribe at once (well inside Yahoo's 2 days). It is an untrusted inbound surface: it can only unsubscribe the one recipient its token names, records a `delivery_event` with scheme `one_click_token`, and is rate-limited. A GET shows a confirmation page and changes nothing.

## 9. Open and click tracking (off by default)
Both off for every tenant until a tenant admin opts in per connection (`trackingEnabled`, `trackingPolicyRef`). Transactional mail is never tracked (schema). When enabled:
- **Clicks** rewrite links to our redirect with a `linkId`; the event keeps `linkId`, never the URL or query. A click is per-recipient tracking too, so the same consent rule as opens applies: no rewrite for a recipient in a consent-required country without a granted tracking consent (`EML-010`).
- **Opens** use a tracking pixel, which reads the recipient's device. No pixel is inserted for a recipient in a country whose pack requires consent for tracking, unless the contact holds a granted tracking consent. Whether PDPL (KSA, Qatar), UAE PDPL or Egypt's law requires consent for open tracking is UNVERIFIED pending counsel. LEG-012 covers cross-border model processing, not this, so the question is Q-764. Until it is answered, all four phase-1 countries count as consent-required for opens and clicks (fail closed, `EML-010`).
- **Pixel and the no-remote-images rule** (Q-765, decided by Eldon 2026-12-04, option A). The [prompt-injection-defence](../docs/security/prompt-injection-defence.md) section 5.2 rule covers model output and untrusted content. A tracking pixel that platform code inserts, at a URL platform code builds (never chosen by the model or taken from content), under the consent rule above, is allowed. Open tracking stays off for every tenant until DSC-026 implements this consent gate (`EML-010`), even where `trackingEnabled.opens` is set. The pixel URL is on a platform-controlled host and carries only an opaque platform-generated token: no address, contact id, parameters or other content- or model-derived value in its path or query.
- Open counts are noisy (image proxies and privacy features open mail automatically; UNVERIFIED for any figure) and never drive a deterministic decision on their own (BPL-066 decides A/B winner rules).

## 10. Rate limits and warm-up
Sends are paced by the connection's `rateLimit` (below the provider's own quota) and by tenant budget caps (`EML-007`, retry after the window). A new connection or sender domain starts in `warmup.state: warming` with `marketingDailyCap` (placeholder schedule: 50 a day, doubling daily while complaint rate stays below 0.1% and hard-bounce rate below 2%; Q-729). Transactional mail is not capped by warm-up. At or above a 0.3% complaint rate (the Gmail and Yahoo ceiling, section 4) campaign sends on the connection pause and the Owner is alerted.

## 11. Error codes
| Code | Meaning | Retry |
|---|---|---|
| `EML-001` | Webhook signature, basic auth, token or source IP check failed | no |
| `EML-002` | Unknown or unbound endpoint or connection, or an event whose `sendRef` is not a send on that connection | no |
| `EML-003` | Sender domain not verified (SPF, DKIM, DMARC alignment) or From domain mismatch | no |
| `EML-004` | No granted email marketing consent for this contact and country | no |
| `EML-005` | Recipient suppressed for this purpose | no |
| `EML-006` | Marketing send without valid RFC 8058 headers or body unsubscribe link | no |
| `EML-007` | Rate, warm-up or tenant budget cap reached | after the window |
| `EML-008` | Provider refused or failed the send | per provider code, with backoff |
| `EML-009` | Content refused by the outbound filter (engine name, secret pattern, unapproved link) | no |
| `EML-010` | Tracking not allowed (tenant not opted in, or consent-required country without tracking consent) | no |
| `EML-011` | Provider account already bound to another tenant | no |
| `EML-012` | Sandbox connection, recipient not on the test allowlist | no |
| `EML-013` | Unknown webhook event type (dropped, alerted, audited) | no |
| `EML-014` | A ref (secret, connection, domain, reply-to, contact, consent, segment, template) belongs to another tenant | no |
| `EML-015` | Staged secret modified or fingerprint mismatch at apply | no; stage again |
| `EML-016` | Provider not supported in this version (no verified webhook scheme) | no |
| `EML-017` | Template revision missing or changed since confirmation and approval (`templateHash` mismatch) | no; confirm again |
| `EML-018` | Template category differs from `purpose`, or `documentRef` is not a tenant document of that type whose party is `contactRef` | no |

## 12. Tenancy, secrets, data class and audit
- **Tenancy.** A connection and its provider account bind to one tenant (`EML-011`). Every ref resolves inside the object's tenant (`EML-014`).
- **Secrets** ([secrets-management](../docs/security/secrets-management.md)): API keys are S11, readable only by that tenant's email send job; webhook verification material is S13, readable only by the receiving endpoint, which never reads S11. Both are C4: never in the Blueprint, events, logs, prompts or errors.
- **Data class** ([data-classification](../docs/security/data-classification.md)): recipient addresses and contact refs are C2 with the PD tag; rendered email bodies are C2 + PD, kept by the provider and by us only as long as the transcript class in [data-retention](../docs/security/data-retention.md) allows (placeholder: shortest until counsel sets it); templates are C2. The suppression list is C2 + PD, stored as keyed hashes. Event data is `personal` and carries no address, subject line or body.
- **Proposed action-policy rows (for SEC, Q-726):** AP-EML-01 transactional send to one contact (R3, human submits, agent may draft); AP-EML-02 marketing campaign or single marketing send (R3, human submits, approval required, never agent-drafted; the approver is a different human from `sentBy` (SOD-DIFF) and passes step-up at the approval moment, decided by Eldon 2026-12-04); AP-EML-03 connect or rotate a provider (R4, a second Owner or admin, step-up, as AP-PAY-04); AP-EML-04 enable open or click tracking (R4, Owner, step-up).
- **Audit.** Every send and every webhook writes an audit record with the Tool API section 8 fields plus `purpose`, `mode`, `templateId`, `templateVersion`, `templateHash`, `consentRef` or `batch`, `sentBy`, `draftedBy`, `confirmationId`, `approvalId`, `payloadHash`, `tracking`, and for webhooks `scheme`, `providerEventId` and `dedupKey`.
- **Events** (contract 4, [events.md](events.md) "Email events"): `email.send_requested`, `email.delivered`, `email.bounced`, `email.complained`, `email.unsubscribed`, `email.opened`, `email.clicked`, `email.suppressed`, `email.suppression_lifted`, `email.webhook_rejected`.

## 13. Sandbox rules
`environment: sandbox` connections use the provider's test or sandbox mode, synthetic contacts and data only (RULES 46). Every send names `testAllowlistRef` and goes only to addresses on that per-tenant allowlist (`EML-012`); a live send names none. A sandbox connection never runs in a production site class (schema). Customer sender domains, DNS records and provider production access (for example leaving the SES sandbox) are go-live items, not build items (ADR-0076 item 23).
