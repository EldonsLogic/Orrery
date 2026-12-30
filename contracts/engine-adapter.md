# Engine adapter

Version: 0.5.0
Status: draft
Owner: eldon
Plan IDs: BPL-025 (this contract, fake, conformance suite), BPL-026 (compiled artifact), BPL-012 and ERP-012 (real adapter), BPL-007 (apply), BPL-027 (integration), BPL-086 (certification binding, ADR-0106), ERP-046 (real adapter half of the binding), BPL-047 (backward-only step references, ADR-0115), BPL-061 (module steps, ADR-0187)

The neutral interface the platform uses to change and inspect a tenant's engine configuration. Today the seed engine (ADR-0002) sits behind it; any engine that passes section 14 can replace it. The input of every changing operation is a compiled artifact ([compiled-artifact.schema.json](compiled-artifact.schema.json)). Background: [engine-adapter architecture](../docs/architecture/engine-adapter.md), [change engine](../docs/architecture/change-engine.md), ADR-0006, ADR-0007, ADR-0013, ADR-0016.

## 1. Scope
In scope (configuration path): `capabilities`, `provision_site`, `site_status`, `plan`, `preview`, `apply`, `rollback`, `export_config`, `sync_members`, `health`.
Out of scope for 0.1.0 (stay in the architecture doc until a later contract): `execute` and `query` (Tool API runtime), `subscribe` (record events), `snapshot`/`restore`, `upgrade`/`downgrade`, `delete_site`. Branding (compiled to tenant tokens by the platform) and integrations (connectors) never reach the adapter.

## 2. Files
| File | Content |
|---|---|
| `engine-adapter.md` | This document: semantics, rules, conformance |
| `engine-adapter/common.schema.json` | Request envelope, platform context, response envelope, site status, shared types |
| `engine-adapter/error.schema.json` | Error object |
| `engine-adapter/{capabilities,site,plan,preview,apply,rollback,export-config,sync-members,health}.schema.json` | One file per operation, `$defs.request` and `$defs.response` (site: `provisionRequest`, `statusRequest`) |
| `compiled-artifact.schema.json` | Contract for the artifact (BPL-026) |
| `examples/compiled-artifact-*.json` | Samples: add a field, add a workflow state, remove a field (destructive) |

All schemas are JSON Schema draft 2020-12 with `urn:platform:contract:*` ids. Cross-file `$ref`s use those ids; validators load all files into one registry.

## 3. Principles
1. **Neutral.** Inputs and outputs speak Blueprint terms (entity, field, workflow, role). No engine type, object, table, column, module or product name crosses this interface.
2. **Tenant from context only.** The tenant is `context.tenantId`, stamped by the internal gateway. No `input` schema has a tenant, user or role field; the artifact carries none.
3. **Fail closed.** Unknown version, unknown step kind, integrity failure, lookup error, missing approval: refuse, change nothing, record an audit id.
4. **Deterministic.** Same site state + same request gives the same plan, preview and export bytes.
5. **No data loss.** Removal is quarantine (hidden, not required, data kept). No operation drops stored data in 0.1.0.
6. **Journaled and recoverable per artifact (ADR-0028, Accepted; ERP-026 open).** Every step and post-condition succeeds, or executed steps are compensated and the site ends on the base revision, or the site is marked `recovery_required` and blocked until a human resolves it (5.6). A site whose state has to be read from the saved copy, and whose copy is damaged, is blocked in the same way (5.6.5). Atomicity is promised only where it is demonstrated; a compensated state is verified by export hash, not assumed.

## 4. Call model
### 4.1 Envelope
Request: `{"context": {...}, "input": {...}}`. Response: `{"ok": true, "result": {...}, "auditId": "aud_...", "replayed": false}` or `{"ok": false, "error": {...}, "auditId": "aud_..."}`. Transport is not fixed (internal HTTP or RPC on the private network); the JSON shapes are.

`context` (common.schema.json): `contractVersion`, `requestId` (ULID), `correlationId`, `tenantId`, `caller.service`, `caller.onBehalfOf` (`kind` user, agent, support or system; `id`; `roleIds`; `supportGrantId` when support), `deadlineMs`.

### 4.2 Authorisation
The adapter authenticates the calling **service** (mutual TLS or signed service token; mechanism is an open question, 16.3) and checks it against this table. `onBehalfOf.roleIds` are resolved by the gateway from the tenant's assignment store (ADR-0007 item 9) and are recorded for audit only; configuration operations never authorise on them and never accept roles from `input`.

| Operation | Allowed `caller.service` | `onBehalfOf` rule |
|---|---|---|
| `capabilities` | any listed service | any |
| `health` | control_plane, observability, operate_gateway | any |
| `site_status`, `export_config`, `plan`, `preview` | control_plane, compiler, simulator | any |
| `provision_site` | control_plane | system or user |
| `apply`, `rollback` | control_plane | production site: user, or support with `supportGrantId`; never agent, never null. Sandbox site: also system or agent |
| `sync_members` | control_plane, identity | system or user |

A refused call returns `permission_denied`, changes nothing and emits exactly one `permission.denied` and no other event (8.2). The calling service is checked before the site's saved copy is read; 5.6.5 has the whole order.

### 4.3 Version negotiation
- `context.contractVersion` must match a value in `capabilities().contractVersions` on major and minor while the major is 0 (minor bumps may break, contracts README rule 1); patch may differ. Else `unsupported_contract_version` with `details.supported`.
- `artifact.artifactSchema` must be in `artifactSchemaVersions`. Else `unsupported_contract_version`. An adapter lists artifact schema `0.2.0` exactly when it lists a 0.2 contract version (since 0.2.0, ADR-0072): it then owes the 9.4 active-key check. An adapter that speaks only 0.1 does not list `0.2.0`, so it refuses a derived reorder with `unsupported_contract_version` (ADP-C-072). The request's contract minor and the artifact's schema minor must match: a request stating contract `0.1.x` with an `artifactSchema` `0.2.0` artifact, or `0.2.x` with `0.1.0`, MUST be refused with `unsupported_contract_version`, no effect (ADP-C-072). A caller on 0.2 therefore sends 0.1.0 artifacts at contract 0.1.x. Since 0.3.0 (ADR-0106) the same rule extends to the third pair: an adapter lists artifact schema `0.3.0` exactly when it lists a 0.3 contract version, and then owes both the 9.4 active-key check (0.3.0 may carry derived reorders) and the component eligibility check of 4.4; a request stating contract `0.3.x` with an artifact of schema `0.1.0` or `0.2.0`, or `0.1.x` or `0.2.x` with `0.3.0`, MUST be refused with `unsupported_contract_version`, no effect (ADP-C-074). The compiler emits `0.3.0` (or `0.4.0` when the target adapter lists it) for every production artifact, and for a sandbox artifact when the target adapter lists `0.3.0` (its `artifactSchemaVersions`); for a sandbox adapter that does not, it keeps the pre-binding shape, and a production compile for such an adapter is refused (ADR-0106). Since 0.4.0 (ADR-0115, Proposed) the fourth pair: an adapter lists artifact schema `0.4.0` exactly when it lists a 0.4 contract version, and then owes the 0.3 checks and the backward-reference duties of 9.4 item 7; a request stating contract `0.4.x` with an artifact of an older schema, or an older contract with `0.4.0`, MUST be refused with `unsupported_contract_version`, no effect (ADP-C-077). An adapter that lists `0.4.0` MUST also state `features.splitLinkCycles` (5.1), because a 0.4.0 artifact or its inverse may carry a split Link cycle (9.4 item 7); the compiler never assumes the feature and refuses a 0.4.0 compile for an adapter that does not state it (`CMP-ART-007`). The compiler emits `0.4.0` only when the target adapter lists it. Since 0.5.0 (ADR-0187, Proposed) the fifth pair: an adapter lists artifact schema `0.5.0` exactly when it lists a 0.5 contract version, and then owes the 0.4 checks, `features.splitLinkCycles` and the module duties of 9.4 item 8; a request stating contract `0.5.x` with an artifact of an older schema, or an older contract with `0.5.0`, MUST be refused with `unsupported_contract_version`, no effect (ADP-C-079). The compiler emits `0.5.0` only when the target adapter lists it and the diff has an op at or below `/modules`; every other compile keeps the version, and the bytes, it has without `0.5.0`. For an adapter that does not list it, a module change is refused (`CMP-ART-001`).
- `artifact.engineTarget.adapter` must equal `adapterId` (other than the engine adapter's legacy alias in section 16, item 12); `versionSet` must be in `versionSets` and equal the site's version set. Else `unsupported_engine_target`.
- A step kind the adapter lists as `unsupported` (or does not list) makes `plan` reject; `apply` returns `unsupported_step_kind`.

### 4.4 Component eligibility (since 0.3.0, ADR-0106, Q-297)
Eligibility is first a compile and publish gate (BPL-027): the compiler refuses a component its registry does not allow for the environment. The adapter re-checks it as defence in depth and fails closed:
- When: on every operation that carries an artifact (`plan`, `preview`, `apply`, `rollback`), after the integrity check (9.1) and the 4.3 target check, before anything else touches the site. It checks `components[]` of the artifact and of its embedded `inverse` (for `rollback`, the inverse of `forwardArtifact` is what runs, so it is always checked).
- Rule: each component's `certificationLevel` must be allowed for the site's class. `sandbox`: `tested`, `reviewed`, `certified`, `regulated`. `production`: `certified`, `regulated`. `draft` is allowed for no site class. These are the registry's environment levels (`services/blueprint/registry`, ADR-0034); a ledger or tax component below `certified` is therefore never production eligible. A site class other than `sandbox` or `production` allows nothing.
- Refusal: `component_not_eligible`, `ok: false` envelope, stage `validate`, not retryable, no effect, no event. `details.pointer` names the first failing entry in array order (`/components/<i>`, then `/inverse/components/<i>`); details never carry the level or the digest.
- Pre-binding artifacts (`artifactSchema` 0.1.0 or 0.2.0) carry no levels. On a `production` site an adapter SHOULD refuse them with `component_not_eligible` (pointer `/components`) in 0.3.0; the real adapter MUST from ERP-046 (ADP-C-075). On a `sandbox` site they stay accepted while the adapter lists those schema versions. On a site of any other class they are refused like a bound artifact (pointer `/components`): an unknown class allows nothing. The refusal covers `rollback` too, where the forward artifact's schema decides: once an adapter refuses pre-binding artifacts on production, a forward artifact of schema `0.1.0` or `0.2.0` already applied on a production site can no longer be rolled back through the adapter (`component_not_eligible`); the way back is a new bound forward artifact. So no production site may hold an applied pre-binding artifact it may still need to roll back when the adapter starts refusing them (ERP-046).
- Duplicate or unsorted component ids (x-validator-rules) give `invalid_request` with `details.fields` `/components` (or `/inverse/components`), so no entry can shadow another (ADP-C-076). Order: the site-class check first (an unknown class refuses with `component_not_eligible`), then the ids of the artifact and of its inverse, then any level.
- Scope: the check covers the components the artifact lists; nothing yet ties steps to the components they need, so an artifact that omits a component is caught only by integrity and, later, signing.
- Limit: `integrity.contentHash` is computed by the sender and `integrity.signature` is null, so the hash is not authentication. Whoever can alter an artifact in transit or at rest can raise a level and recompute the hash; this check stops a mistaken or stale artifact, not a forged one, until artifact signing (16.8) or a check of `manifestDigest` against a trusted registry lands.

## 5. Operations
| Operation | Input (beyond context) | Result | Side effects | Idempotent |
|---|---|---|---|---|
| `capabilities()` | none | adapter id and version, contract and artifact versions, version sets, step kinds with support level, limits, exported properties, features | none | yes (pure) |
| `provision_site` | `idempotencyKey`, `engineTarget`, `countryPack`, `siteClass`, `blueprintId` | site status | creates one empty site | yes (key, and same params) |
| `site_status()` | none | site status | none | yes (pure) |
| `plan` | `artifact` | `planToken`, `siteConfigHash`, `verdict`, per-step disposition, storage counts, `evidenceRef` | audit record only | yes (pure on state) |
| `preview` | `artifact`, `includeExport` | `verdict`, `predictedExportHash`, optional `predictedExport`, `delta` | audit record only | yes (pure on state) |
| `apply` | `idempotencyKey`, `artifact`, `planToken`, `approvals` | outcome (5.6) | changes configuration | yes (key + artifact) |
| `rollback` | `idempotencyKey`, `forwardArtifact`, `reason`, `approvals` | outcome, `operation: rollback` | applies the stored inverse | yes (key) |
| `export_config()` | none | `exportHash`, `export`, `retained` | none | yes (pure) |
| `sync_members` | `idempotencyKey`, `mode`, `syncVersion`, `members` | counts | creates, updates, disables shadow users | yes (key, syncVersion) |
| `health()` | none | status, checks | none | yes |

### 5.1 capabilities
Lists every kind of the artifact `stepKind` enum, sorted, with `supported`, `gated` (plan always asks for gate approval) or `unsupported`; the three `module.*` kinds are listed exactly when artifact schema `0.5.0` is. `exportedProperties` names, per subject kind, the Blueprint properties the adapter persists and exports; the fake and the real adapter declare the same lists for one contract version (16.3). Its keys are exactly these subject kinds, no others: `settings_company`, `settings_compliance`, `settings_intl` (the Blueprint `settings` sections `company`, `compliance` and `i18n`; the key pattern `^[a-z_]+$` has no digits, so `i18n` is spelled `intl`), `component`, `location`, `entity`, `field`, `relation`, `role`, `workflow`, `state`, `transition`, `approval`, `report`. A kind with no persisted property is listed with an empty array. An adapter that lists artifact schema `0.5.0` has one more key, `module`: the properties of a module node it persists and exports (for example `component`, `entities`, `pipeline`). The property lists inside each key stay open (16.3). Test-only fault hooks (15.1) are never listed and never present in production builds.

`features.splitLinkCycles` (optional, absent means false; since 0.2.1, ADR-0075): true when the adapter plans each step in `seq` order against the site as the earlier steps leave it (5.3), and compensates and restores a split Link cycle as 5.6.3 says. The compiler splits a Link cycle among new entities (9.4) only for an adapter that states it and otherwise refuses the compile with `CMP-ART-007`, so an adapter without the feature never receives a split. An adapter that lists artifact schema `0.4.0` MUST state it (4.3). The fake states it. The real adapter does not yet (Q-722). Since 0.4.0 `capabilities.schema.json` lists the key in `features` (optional, absent means false; required and true when `artifactSchemaVersions` lists `0.4.0`); callers pass it to the compiler from `capabilities().features`, or from the adapter's documented features for an adapter that does not report it yet.

### 5.2 provision_site and site_status
`provision_site` creates one isolated site for the context tenant (ADR-0006) on the requested version set, with the country pack, bound to one `blueprintId`. Same key: stored result, `replayed: true`. New key, same parameters, site exists: current status, no second site. Different `engineTarget` or `blueprintId`: `site_exists_different_target`. When the state has to be read from the saved copy and the copy is damaged, the site is an existing one, never a new one: both operations return `recovery_required`, also for a known key (5.6.5). Site states: `absent`, `provisioning`, `ready`, `applying`, `recovery_required`, `failed`. `applied` is the last artifact applied or rolled back to, with the revision the site matches. No hostnames, database names or engine identifiers are returned. Tenant lifecycle (trial, active, suspended) is the control plane's, not the adapter's.

### 5.3 plan
Checks, in order, after those of 5.6.5 (the calling service, a damaged saved copy, `onBehalfOf`): versions (4.3: `contractVersion`, then `artifactSchema`), the artifact limits (section 11), schema, integrity (9.1), engine target (4.3), component eligibility (4.4), `blueprint.id` equals the site's (`blueprint_mismatch`), `blueprint.base` equals `site.applied.revision` (both null for an initial build; else `base_revision_mismatch`), site not `recovery_required`. The versions come before the schema, so an unknown `artifactSchema` gives `unsupported_contract_version` and not `invalid_request` (ADP-C-020). Then evaluates each step against the live site and the adapter's guardrails and gives a disposition. An adapter that states `features.splitLinkCycles` (5.1) evaluates each step, in `seq` order, against the site as the steps before it in the same artifact would leave it, so a `field.add` or `field.reorder` on an entity the artifact adds is not `subject_missing` (9.4, since 0.2.1); one that does not may judge against the live site, and the compiler sends it no split:

| Disposition | Meaning |
|---|---|
| `ok` | Can run with no human gate |
| `already_applied` | Target state already present for this step (only after a compensated or interrupted run) |
| `gated` | Can run only with a recorded gate approval |
| `blocked` | Cannot run (guardrail, conflict) |
| `unsupported` | Kind not supported by this adapter |

Verdict: `rejected` if any step is blocked or unsupported; else `needs_gate_approval` if any is gated; else `auto_approved`.

Gate rules (aligned with the existing DDL plan gate): a step with `ddlImpact` other than `none` is `ok` only if the adapter proves it is one additive, nullable, non-unique, unindexed storage addition of a supported value type; any other storage change is `gated` (`storage_not_additive`, `multi_statement`, `unique_or_index`) or `blocked`. `semantic` steps are always at least gated. The adapter's `ddlImpact` per step is never lower than the artifact's. Raw storage statements are kept internally under `evidenceRef` for reviewers with engine access and are never returned.

`planToken` binds tenant, artifact `contentHash`, `siteConfigHash` (export hash at plan time) and adapter version, and expires after `planTokenTtlSeconds`.

### 5.4 Plan reason codes
`protected_subject` (guardrail: ledger, tax, audit, security or identity objects), `unsupported_step_kind`, `unsupported_value_type`, `storage_not_additive`, `multi_statement`, `unique_or_index`, `subject_exists`, `subject_missing`, `subject_in_use` (for example a role still assigned), `state_in_use` (records sit in a workflow state being removed), `definition_conflict` (restore of a quarantined element with a different definition, or a reorder whose `order` is not exactly the active keys, 9.4), `recovery_required`, `limit_exceeded`.

What an adapter blocks (since 0.4.2, Q-968, ADR-0180 Proposed): an adapter blocks a step it cannot build in full, rather than apply part of it and answer `applied`, and takes a case off that list only when it builds that case in full. The reason code is `unsupported_value_type` unless a more specific code of this list fits: `unique_or_index` for a uniqueness or an index it cannot build (the engine adapter gives it for a unique or indexed field that an add would create without that constraint, and for a `field.set_property` of `/unique` the engine does not already hold); a step kind it does not support at all is `unsupported` with `unsupported_step_kind` (5.3). One exception (Q-961 option 1, both founders 2026-12-24): a step may be answered `applied` while a setting it carries is neither written nor enforced on the engine, when the adapter names that setting in its own list of such settings (for the engine adapter, the part "Still answered applied and not written" of `apps/engine/change_engine/change_engine/adapter/README.md`) and the plan lists each one in plain words before the owner approves. Never allowed on that list: a "who may see this field" rule (`visibleToRoles`) or a report filter that nothing enforces, which is refused, and an inline list on a built-in record that the mapping does not name (below). Not built: the plan has no place for that list (`plan.schema.json` is closed), so no plan carries it and nothing shows it to the owner; until a contract version adds one, the engine adapter answers its listed settings `applied` as before (Q-961: until then the code stays as it is). Known departures of the engine adapter today: it refuses a `visibleToRoles` rule that nothing enforces, but not yet a report's `filters` (written empty, and still on its list); and the few settings it can find only by an engine read (named in that README) are answered `applied` without being on its list, so they are outside the exception. Lists on a built-in record: on an entity that the reviewed engine mapping ([engine-mapping.md](engine-mapping.md)) maps to a built-in engine record, an inline list (a relation of kind `child_table` or `many_to_many`, or of cardinality `many`) is accepted only when the mapping names it, that is when it is the `parent.relation` of a child entry whose `parent.blueprintEntity` is that entity (the mapping names the engine record's field for it in `parent.engineField`), and it points to that child entry's `blueprintEntity`. Every other inline list on such an entity: an adapter that builds on an engine blocks it with `unsupported_value_type`, because a list kept only in the adapter's own record is not built; an adapter with no engine behind it (the fake, the in-memory adapter) may keep it in its own record and apply it, and its export then lists that relation with the `id`, `target` and `kind` the step gave (ADP-C-078).

### 5.5 preview
Same checks as `plan`. Returns the export the site would have after a successful apply (`predictedExportHash`, `predictedExport` when asked) and a `delta` of neutral changes (`add`, `replace`, `remove`, `reorder`, `quarantine`, `restore`, `disable`, `enable`) sorted by pointer. Built for the owner-facing explanation: everything in it is neutral. No side effects. When `features.previewPredictsExport` is true (required of the fake; the real adapter states it), the hash must equal the `exportHash` after apply.

### 5.6 apply
Six audited stages, in this order (names map to the existing change engine, section 13):

| Stage | Does | Failure gives |
|---|---|---|
| `acquire` | Look up `idempotencyKey` first (a known key with the same input returns the stored outcome, or `in_progress` while it runs; with other input `idempotency_conflict`); then take the site lock (one apply or rollback per site); then create the operation record (5.6.1) | `idempotency_conflict`, `concurrent_change` (retryable), `recovery_required` when the state has to be read from the saved copy and the copy is damaged (5.6.5; this comes before the look-up of the key), all before the record exists |
| `inspect` | Re-run every plan check; verify `planToken` (same artifact, same tenant, not expired, current export hash equals `siteConfigHash`); check `approvals` | `plan_token_invalid`, `plan_rejected`, `approval_missing`, `base_revision_mismatch`, `recovery_required` |
| `prepare` | Persist the durable intent (operation id, artifact hash, plan evidence, approvals) and its audit record before any change | `failed_clean` |
| `execute` | Run steps in `seq` order | go to `compensate` |
| `reconcile` | Read back the configuration, verify every post-condition | go to `compensate` with `postcondition_failed` |
| `finalize` | Persist the outcome, update `site.applied`, emit events, release the lock | `recovery_required` if the outcome cannot be persisted |
| `compensate` | Only on failure after `execute` began: undo executed steps in reverse order with the matching steps of the stored inverse (same pointer); with no stored inverse (initial build) as in 5.6.2 | `recovery_required` if any compensation fails |

Approvals: `changeApproved` always; `gateApproved` when the verdict is `needs_gate_approval`; `teamReviewed` when `risk.requiresTeamReview`. The adapter checks presence and format and records them; their truth is the control plane's (15.3).

Outcome `status`:
| Status | Meaning | Site after |
|---|---|---|
| `in_progress` | Returned to a retry with the same key while running | locked |
| `applied` | All steps and post-conditions passed | target revision |
| `already_applied` | Site already holds this artifact (different key) | unchanged |
| `rejected` | Refused in `inspect`; nothing changed | base revision |
| `failed_clean` | Failed in `prepare`; nothing changed | base revision |
| `compensated` | Failed during `execute` or `reconcile`; executed steps undone | base revision, active export identical to before |
| `recovery_required` | Partial state could not be undone or the outcome could not be persisted (5.6.5 names the other cause, which is refused before there is an outcome) | blocked for apply and rollback until a human resolves it |

Recovery is compensation and forward repair, not one database transaction (ADR-0028): storage changes commit implicitly in the seed engine (UNVERIFIED for any other engine), so the adapter must journal each executed step in the `prepare` record and its own audit store. `compensated` means the active export hash equals the pre-apply hash; quarantined leftovers from compensated additions appear only in `retained`.

Change classes (ADR-0028). Every step falls in one class, and the recovery differs: (1) transactional change that truly rolls back; (2) partially applied configuration, recovered by compensation or forward repair; (3) a posted financial document, corrected only by correcting entries, never by this adapter's rollback; (4) an external submission or send, which cannot be undone. This contract's steps are classes 1 and 2 only. Classes 3 and 4 carry a durable operation identity in their own contracts, and a visible outcome is reconciled before any retry.

Restore rule: an add step (`*.add`, `*.upsert`, `*.enable`) whose subject is quarantined or disabled with an identical definition restores it with its data; with a different definition the step is `blocked` (`definition_conflict`). The same holds for `module.enable`: a module that was switched off comes back as it was, and its settings are changed by a `module.configure` of a later artifact.

#### 5.6.1 Operation record
The operation record of an `apply` or `rollback` exists from the moment `acquire` succeeds: the key is bound to the input hash, the lock is held, and the record holds `operationId`, operation, input hash and artifact id. Everything refused before that moment (validation, authorisation, versions, integrity, engine target, limits, `tenant_not_found`, `site_not_ready`, `idempotency_conflict`, `concurrent_change`, and `recovery_required` for a damaged saved copy, 5.6.5) returns the `ok: false` envelope, stores nothing under the key and emits no event except `permission.denied` for 4.2. Everything decided from `inspect` on returns `ok: true` with an outcome (status `rejected` or later), is stored under the key and emits the events of 8.2. `prepare` makes the record durable before the first change; the step journal is appended to it.

#### 5.6.2 Compensation without a stored inverse (initial build)
An initial build (base null) carries no inverse (9.6). Its compensation is the removal from the active configuration of what this apply created, derived from the step journal, never from the live site: each executed step is undone newest first by `*.add` to `*.quarantine`, `*.upsert` or `*.enable` to `*.disable` (same pointer), and `settings.set` to a `settings.set` of the value the journal recorded before the step ran (the property is unset when it had none). Any other step kind in an artifact without an inverse cannot be compensated and ends `recovery_required`. Each undo step is journaled with phase `compensate` before it runs. Removal follows principle 5: no stored data is dropped; created elements end in `retained` as quarantined or disabled. Success is verified as for any compensation: the active export hash equals the pre-apply hash (for a new site, the empty export). This is compensation inside a failed apply; rolling back a successful initial build is still not an adapter operation (5.7).

#### 5.6.3 Split Link cycle: compensation and restore (since 0.2.1, ADR-0075; adapters that state `features.splitLinkCycles`)
A split (9.4) is an `entity.add` whose closing Link fields follow as `field.add` steps on that entity in the same artifact, and sometimes a `field.reorder` of its fields.
- Compensation, with or without a stored inverse: an executed `field.add` or `field.reorder` on an entity that an executed `entity.add` of the same run created or restored is not undone on its own (it is journaled with phase `compensate` and marked `compensated`). The entity's own undo, `entity.quarantine`, runs later (newest first) and retains the entity with every field, in its current order. The stored inverse has no step at those pointers.
- Restore: the intended definition of such an `entity.add` is its `definition` plus the definitions of the `field.add` steps on that entity, in step order, then in the `order` of the artifact's `field.reorder` of `<entity>/fields` if there is one. A fault inside the split (at one of its `field.add` steps or at its `field.reorder`) leaves a retained entity that holds the `entity.add` `definition` plus a leading part of the split `field.add` definitions in step order (all of them, unreordered, when the fault is at the reorder). `plan` accepts as restorable the intended definition and each of these partial ones, and gives `definition_conflict` (5.4) for any other retained definition; after such a restore the split `field.add` steps whose fields are still missing, and the `field.reorder`, run normally. A `field.add` of the split whose field the restore brought back with the same definition is not `subject_exists`; it runs as a no-op.

#### 5.6.4 Detached relation and workflow link: compensation and restore (since 0.4.0, ADR-0115; adapters that list artifact schema 0.4.0)
In a 0.4.0 artifact an `entity.add` carries no `relations` and no `workflow`; they follow as phase 5 `relation.add` steps (pointer order) and one phase 10 `entity.set_property` with property `/workflow` on that entity (9.4 item 7). Together with the split steps of 5.6.3 these are the entity's detached steps, in step order.
- Compensation, with or without a stored inverse: an executed detached `relation.add` or `/workflow` link on an entity that an executed `entity.add` of the same run created or restored is not undone on its own (journaled with phase `compensate`, marked `compensated`). The entity's own undo, `entity.quarantine`, retains the entity with every relation and its link as they are.
- Restore: `plan` accepts as restorable a retained entity whose definition equals the 5.6.3 intended definition (or one of its 5.6.3 partial ones) plus the definitions of a leading part, in step order, of the entity's detached `relation.add` steps, plus `workflow` equal to the link step's `after` only when every detached `relation.add` is included (a fault between create and link leaves such a partial definition). Any other retained definition gives `definition_conflict` (5.4). At the `entity.add` the adapter restores only what 5.6.3 restores; retained relations and a retained workflow link stay inactive until their own steps run, so the site never names an element that an earlier step has not yet created or restored (for example a workflow that is still disabled until its phase 9 `workflow.upsert`).
- A detached `relation.add` or `/workflow` link whose relation or link the restore kept with the same definition (or value) is not `subject_exists` and not `definition_conflict`: it runs and re-activates it. A detached step whose relation or link is missing runs normally.

#### 5.6.5 The two causes of `recovery_required` (since 0.4.1, ADR-0171)
| Cause | Where it is returned | Form |
|---|---|---|
| A partial change that could not be undone, or an outcome that could not be persisted | The `apply` or `rollback` that caused it, then every later `apply` and `rollback` (in `inspect`) and the verdict of `plan`; `site_status` gives it as the site's state | outcome, verdict or state |
| The site's state has to be read from the adapter's saved copy, and the copy is damaged (defined below) | Every operation that needs that state, `site_status`, `health` for the tenant and `provision_site` included, at one place in the order of the checks (below). The error names the stage `acquire`, also for an operation that has no stages of its own | `ok: false` with the error; nothing is changed, nothing is stored under a key, no event (8.2) |

This section binds every adapter that reads a saved copy, whatever contract versions it lists (5.1).

**Damaged** means that the copy exists and cannot be parsed, or holds something the adapter would not have written: a value of the wrong kind, a value outside the allowed set, or a required part missing. Four cases follow from this:
- A key that the adapter does not know, in a part whose keys the adapter sets, makes the copy damaged. A newer release may have written it, and the next write would drop it without a word.
- A copy of an older release that lacks a part which became required later is damaged, unless the release that made the part required has a written rule for reading such a copy. The adapter never fills the gap with a guess.
- A copy whose parts contradict each other is damaged, for example an `applied` that its own history of applied artifacts (5.7) does not hold.
- A copy that carries the id of another tenant than the one it was read for is damaged.

Each of them blocks the site until a person has looked at it. None is read as "no site".

**Order.** One order holds for every operation, so that a damaged copy has one answer:
1. The operation, the size and the `context` of the request. They name the tenant and the calling service.
2. The calling service (4.2). A service that is refused gets `permission_denied` and its one `permission.denied` event, never `recovery_required`.
3. The site's state. When it has to be read from the saved copy and the copy is damaged, the answer is `recovery_required`, whatever else is wrong with the request and also for an `idempotencyKey` that is known.
4. The `onBehalfOf` rule of 4.2. For `apply` and `rollback` it needs the site's class, which is part of the state. For `provision_site` and `sync_members` it does not, and it stands here all the same, so that one order holds for every operation. On a damaged copy this rule is not reached: a call from an allowed service gets `recovery_required`, whoever it is made for, and no `permission.denied` event (8.2). The audit record is written as for every call (8.1).
5. Every other check, for an artifact in the order of 5.3, then the stages of 5.6. A `plan` with a wrong hash gives `recovery_required` while the copy is damaged, and `artifact_integrity_failed` once it is repaired.

The first cause keeps its own place: it is the last check of 5.3 and a check of `inspect`.

The adapter reads the saved copy only when its own store has no record of the site. While the store has one, a damaged copy blocks nothing and `health` does not show it: the store is the source of truth, and the next write of the state replaces the copy. The rules below are for a site that is blocked.

Rules for both causes:
- `apply` and `rollback` stay blocked until a person has resolved the cause. A retry gives the same answer, and no automatic repair clears it.
- A damaged copy is never taken for "no site": `provision_site` would then write its defaults over a site in use. It is never deleted, neither by the adapter nor by the person who repairs it, who saves it outside the database before changing it. For a copy at a site that the adapter's own store holds, the answer to Q-1011 below applies.
- A copy that could not be reached (engine down, connection lost, a failed switch to the site) is not damaged: that is `engine_unavailable`, which may be retried.

Known limit: a copy that is gone is not a damaged copy. When neither the adapter's own store nor the tenant's database holds a record of the state, the site is read as "no site" even if it exists, and `provision_site` would write its defaults over it. Both founders have answered that a person has to look first in that case (Q-1000, 2026-12-26). That part is not built yet: this contract does not yet ask an adapter to notice it, and the limit stands until a later change does.

**A damaged copy at a site that the adapter's own store holds (Q-1011, answered by both founders on 2026-12-27: the adapter may repair it).** The text above can be read in two ways when the store holds the site and the site is blocked by the first cause: the next write replaces the copy, or the copy is never deleted. Eldon was asked "May the system repair a damaged setup copy from its own record?" and answered "Yes, repair it" ([comment](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8121870755)). The partner answered option 1; [the comment](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8120490804) gives this point as "option 1: the adapter may repair the damaged copy from its own record, the site stays blocked". So:
- The store holds a record of the site, blocked or not: the adapter may replace the damaged copy, only with the store's own record, and only if the copy has not changed since it was read. A blocked site stays blocked: the write changes the copy, not the block.
- The store holds no record: the adapter writes nothing and deletes nothing, and every operation that needs the state answers `recovery_required`. The rule that a person saves the copy outside the database before changing it is for this case.

The condition on a change since the read is the repair's own: an operation that holds the site's lock writes its copy without it. The repair is not built in full on `main` yet: there the adapter leaves a copy that it cannot parse as it is, and after a failed read it can replace a copy without a write token that it has not seen. ERP-022 (#1047, not merged) closes both.

The second cause emits no event, so the caller that receives the error, or the monitoring that calls `health`, tells the team. The [run book](../docs/runbooks/adapter-recovery-required.md) has the steps for the first cause; ERP-022 (#1047) adds those for the second.

### 5.7 rollback
Input is the **forward** artifact; the adapter uses its embedded `inverse`. The outcome's `artifactId`, `steps` and `postConditions` are those of the inverse that ran. After a successful rollback, `site.applied` names the artifact the site was on before the rolled-back one was applied (the artifact rolled back to, whose target revision equals the forward base), never the inverse; the adapter keeps the per-site history of applied artifacts for this. Because an initial build cannot be rolled back, `site.applied` never returns to null through rollback. Checks: integrity of both; `forwardArtifact.artifactId` equals `site.applied.artifactId` (else `rollback_not_possible`, `reasonCode` `not_latest`); `inverse` not null (`no_inverse`); `risk.irreversibleSteps` is 0 (`irreversible_step`). Then it runs `plan` and the six stages of `apply` on the inverse internally. A rollback whose inverse plan needs the gate requires `approvals.gateApproved`. Destructive inverse steps are quarantine (build-states rollback rule 3). Ledger-affecting records are never rolled back (build-states rule 6); the adapter refuses inverse steps on protected subjects like any other step. Rolling back an initial build is not an adapter operation: the sandbox is destroyed (build-states rule 1).

### 5.8 export_config
Returns the active configuration in Blueprint shape (`export`), its `exportHash`, and `retained` (quarantined or disabled elements, by pointer, not hashed). Rules:
- Canonical JSON as bpdiff: sorted keys, separators `,` and `:`, UTF-8, no ASCII escaping, no NaN. `exportHash` = `sha256:` + hex of those bytes of `export`.
- Elements hold only `capabilities().exportedProperties` for their kind. No timestamps, engine-generated ids, record counts, secrets, hostnames or user data.
- Arrays of elements sorted by `id`, except order-significant collections, which keep Blueprint order: entity fields, select options, workflow states, approval steps, report metrics (bpdiff `orderSignificant`).
- Modules (since 0.5.0) are an object by module key, as in the Blueprint, never an array; every array inside a module keeps its Blueprint order. The key `modules` is absent when no module is on, so the export of a site without modules has the bytes it had before. A module that is off is in `retained` as `disabled`.
- Two sites holding the same configuration produce identical bytes. Apply then rollback gives the pre-apply bytes (G1 acceptance, spec 02).

### 5.9 sync_members
Reconciles shadow engine users with the tenant's memberships (ADR-0007 items 4, 9, 11, 13). `memberRef` is an opaque per-tenant id, never an email, phone or global person id. `full` mode disables every shadow user not listed; `delta` touches only listed members. `syncVersion` is monotonic per tenant; a version not above the last applied gives `stale_sync_version` (a replay with the same key returns the stored result). Every `roleId` must be an active role in the applied configuration, else `unknown_role` and nothing changes (all or nothing per call). Shadow users have no password, API key or email delivery and cannot sign in; the schema has no field for any of these. Removing a member disables, never deletes, the shadow user (tenant records keep the display name for audit). Called on every assignment change and after every apply that changes roles (ADR-0007 item 9).

### 5.10 health
With a tenant context: that site's checks. With `tenantId: "platform"`: adapter and shared-pool checks. No tenant data.

## 6. Errors
Error object: error.schema.json. `code` is stable; `messageKey` is `errors.adapter.<code>`; there is no free-text message. `details` may hold only `stepSeq`, `pointer`, `postConditionId`, `reasonCode`, `fields`, `limit`, `allowed`, `actual`, `supported`. Engine messages, object names, SQL, file paths and stack traces go to the adapter's internal log under the same `auditId`, never into a response.

| Code | When | Retryable |
|---|---|---|
| `invalid_request` | Schema failure of context or input, unknown key | no |
| `unsupported_contract_version` | 4.3 | no |
| `unsupported_engine_target` | 4.3 | no |
| `unsupported_step_kind` | apply with a kind the adapter does not support | no |
| `permission_denied` | 4.2 | no |
| `approval_missing` | a required approval reference absent | no |
| `tenant_not_found` | no site record for the context tenant | no |
| `site_not_ready` | site absent, provisioning or failed | yes, later |
| `site_exists_different_target` | provision with other parameters | no |
| `artifact_integrity_failed` | hash or id mismatch, signature failure (when enabled) | no |
| `artifact_not_found` | rollback with an artifact the site never applied | no |
| `component_not_eligible` | 4.4: a component's certification level is not allowed for the site's class (since 0.3.0) | no |
| `blueprint_mismatch` | artifact Blueprint id differs from the site's | no |
| `base_revision_mismatch` | site not on the artifact's base revision | no (recompile) |
| `plan_rejected` | verdict rejected | no |
| `plan_token_invalid` | missing, foreign, expired or stale token | yes, after a new plan |
| `concurrent_change` | site lock held | yes, `retryAfterMs` |
| `idempotency_conflict` | key reused with other input | no |
| `recovery_required` | site blocked by an unresolved partial change, or the site's state has to be read from the saved copy and the copy is damaged (5.6.5); a person has to resolve it | no |
| `postcondition_failed` | a post-condition failed (in outcome, status compensated) | no |
| `rollback_not_possible` | 5.7 | no |
| `stale_sync_version` | 5.9 | no |
| `unknown_role` | 5.9 | no |
| `limit_exceeded` | section 11 | no |
| `timeout` | deadline passed before a result; retry with the same key | yes |
| `engine_unavailable` | engine down or overloaded | yes |
| `internal_error` | adapter bug | maybe |

Errors before the operation record exists (5.6.1: validation, authorisation, versions, integrity, limits, site lookup, and the `acquire` failures `idempotency_conflict`, `concurrent_change` and `recovery_required` for a damaged saved copy) use the `ok: false` envelope. Once an operation record exists, `apply` and `rollback` return `ok: true` with an outcome whose `error` explains a non-success status.

## 7. Idempotency, timeouts, retries
- Keys are scoped `(tenant, operation, key)` and bound to the sha256 of the canonical `input`. Same key, same input: stored result, `replayed: true`, no new effect, no new event. Same key, other input: `idempotency_conflict`. While a damaged saved copy blocks the site, both get `recovery_required` instead (5.6.5). Retention at least 30 days (`idempotencyRetentionSeconds`).
- `plan`, `preview`, `export_config`, `site_status`, `capabilities`, `health` are read-only and need no key.
- Default deadlines (UNVERIFIED until the 50-tenant spike, ERP-002): capabilities, health, site_status 5 s; export_config, sync_members 60 s; plan, preview 60 s; apply, rollback 600 s; provision_site 1800 s. Callers pass the budget in `deadlineMs`.
- When the deadline passes mid-operation the adapter finishes or compensates the current artifact; it never stops between steps leaving a partial state. The caller retries with the same key and receives `in_progress` or the final outcome; the operation never runs twice.
- Retry only on `retryable: true`, exponential backoff from 1 s, at most 5 attempts, honouring `retryAfterMs`.

## 8. Audit and events
### 8.1 Audit
Every call, success or failure, writes an internal audit record with `auditId`, `requestId`, `correlationId`, tenant, caller service, `onBehalfOf`, operation, input hash, artifact id, outcome or error code, stage timings. Plan evidence and engine diagnostics are stored under the same id, internal only.

### 8.2 Events (contract 4 names only)
The adapter is the only producer of these; the control plane must not emit them again. It hands them to the platform producer, which stamps `tenant_id`, `sequence` and `actor` (events.md section 1 rules). `data` follows `blueprint_event` in the event registry.

| Trigger | Type | `data` |
|---|---|---|
| apply ends `applied` | `blueprint.applied` | `change_id` = artifactId, `revision` = target revision |
| apply ends `rejected`, `failed_clean`, `compensated` or `recovery_required` | `blueprint.apply_failed` | `change_id`, `revision` = target revision, `error_code` |
| rollback ends `applied` | `blueprint.rolled_back` | `change_id` = forward artifactId, `revision` = base revision |
| rollback fails | `blueprint.apply_failed` | `change_id` = inverse artifactId, `error_code` |
| any call refused by 4.2 | `permission.denied` | per registry |

Exact events per case (one call, exactly these, each once; a rejection records the refusal, it does not change the site):
| Case | Response | Events |
|---|---|---|
| Refused by 4.2 (on a damaged saved copy only the calling service is checked, 5.6.5) | `ok: false`, `permission_denied` | one `permission.denied` |
| Any other refusal before the operation record exists (5.6.1), any operation | `ok: false` | none |
| `apply` or `rollback` ends `rejected` in `inspect` (`plan_token_invalid`, `plan_rejected`, `approval_missing`, `unsupported_step_kind`, `blueprint_mismatch`, `base_revision_mismatch`, `recovery_required`, `artifact_not_found`, `rollback_not_possible`) | outcome `rejected` | one `blueprint.apply_failed` |
| `apply` or `rollback` ends `failed_clean`, `compensated` or `recovery_required` | outcome | one `blueprint.apply_failed` |
| `apply` ends `applied` / `rollback` ends `applied` | outcome | one `blueprint.applied` / one `blueprint.rolled_back` |
| `already_applied`, a replay, `in_progress`, a `timeout` response (its stored outcome emitted its own event once) | outcome or `ok: false` | none |
| `plan` or `preview` with any verdict, `export_config`, `site_status`, `capabilities`, `health`, `provision_site`, `sync_members` | any | none (section 10 proposes events for the last two) |

Role assignment events (`role.assigned`, `role.revoked`) belong to the membership store, not to `sync_members`.

## 9. Compiled artifact rules (BPL-026)
### 9.1 Identity and integrity
`integrity.contentHash` = sha256 of the canonical JSON (5.8 rules) of the artifact without `artifactId` and `integrity`; the embedded inverse is hashed as it stands. `artifactId` = `art_` + the first 32 hex characters. `integrity.signature` is null in 0.1.0; it is the extension point for ed25519 signing of `contentHash` by the compiler (needs an ADR, key custody open, 16.8). Adapters verify the hash on every call that takes an artifact. The hash proves the artifact is whole, not who made it: it is not authentication while `signature` is null (4.4 limit).

### 9.2 Hashes from the Blueprint diff
`blueprint.base.hash` and `blueprint.target.hash` are bpdiff `blueprint_hash()` values (sha256 of the canonical whole revision). `diffHash` is the sha256 of the canonical bpdiff diff object (forward) or of `invert(diff)` (inverse). `risk.counts`, `total`, `maxImpact`, `touchesCompliance`, `touchesAccess` are copied from the diff's `risk`; `needsDdlPlanGate` is the diff value or any step with `ddlImpact` other than `none`.

### 9.3 From diff ops to steps
Every diff op appears exactly once: in one step's `sourceOps` or in `skippedOps`; the one exception is a split Link cycle (9.4), whose `field.add` and `field.reorder` steps repeat their `entity.add`'s op, and since 0.4.0 the `relation.add` and `entity.set_property /workflow` steps detached from an `entity.add` (9.4 item 7), which repeat it too. Coalescing: ops under a workflow (states, transitions, guards) become one `workflow.upsert` with the whole target workflow; under a role (permissions, scope) one `role.upsert`; under an approval (steps, conditions) one `approval.upsert`; under a report (metrics, filters) one `report.upsert`; component parameter changes become `component.configure`. `add` of an element: `*.add`, `*.upsert` or `*.enable`. `remove` of an entity, field, option or relation: `*.quarantine`; of a binding, location, component, role, workflow, approval or report: `*.disable`. `replace` inside an entity, field, relation or binding: `*.set_property` with `property`, `before`, `after`; under company, compliance, `i18n.defaultLocale` or `i18n.labelOverrides`: `settings.set` (`labelOverrides` is a locale setting, exported as a `settings_intl` property, not a glossary; ADR-0057, Q-52). `reorder` of fields or options: `field.reorder`, `option.reorder` with the full key order. Skipped: `meta/*`, `branding`, `integrations`, `i18n.glossary`, `provenance`. A step's `impact` is the highest impact of its source ops (bpdiff order).

Modules (since artifact schema 0.5.0, ADR-0187): a change of `modules.<key>` is at most one step for each module (the schema refuses a second), with subject `{kind: "module", id: <key>, parents: []}` and pointer `/modules/<key>`. A module that is new: `module.enable` with `definition`, the whole target node. A module that is gone: `module.disable` with `definition`, the whole base node. Any change inside a module: one `module.configure` with `before` and `after`, both whole nodes, because settings depend on each other and a half-applied module is not valid. A change of a module's `provenance` alone is skipped (`provenance`). When the base or the target has no `modules` at all the diff has one op, at `/modules`; each module's step repeats it in `sourceOps`. The node carries the concept bindings (`entities.<concept>`), which with the module key are the concept ids of [engine-mapping.md](engine-mapping.md). A module's keys are `crm`, `projects`, `manufacturing` and `marketing`; another one is refused until a version of this contract names it and its ledger rule (9.5).

Element keys: a field, relation, binding, workflow state and every other keyed element is keyed by `id`; a select option by `value`; an approval step by `order` (the bpdiff model). Everywhere an option appears in an artifact, its key is its `value`: the last pointer segment of an `option.*` step and of a `derivedFrom` entry, `subject.id` of an `option.add` or `option.quarantine`, the items of `params.order` and `params.previousOrder` of an `option.reorder`, and `expected` of an `order_equals` on an option list. An adapter keys options by `value` when it resolves, quarantines, restores, reorders or exports them, never by an engine id or a position, and exports each option with its `value`.

Derived reorder (ADR-0072, since artifact schema 0.2.0): `*.add` carries no position, and the adapter restores a quarantined element with the same definition at its former index, which depends on site history the compiler cannot see. So when the diff has no `reorder` op for a field or option list of a parent present in both revisions, and that list has an add (an add may always be a restore), or the adapter's placement misses the target in either direction (several restores in one list), the compiler emits a `field.reorder` or `option.reorder` with `sourceOps: []` and `derivedFrom` listing, sorted, the `add` and `remove` ops of that list it reconciles (any add, including a plain append, a rename, several removals). Only these two kinds may carry `derivedFrom`, and only a step with `derivedFrom` may have empty `sourceOps`. The exactly-once rule is unchanged: each `derivedFrom` op is also in the `sourceOps` of the step that implements it (`*.add`, `*.quarantine`); `derivedFrom` does not count. Its `impact` is the highest impact of its `derivedFrom` ops. An artifact with a derived reorder has `artifactSchema` 0.2.0; every other artifact stays 0.1.0.

`params.definition` is the Blueprint node copied verbatim (target revision for add, upsert, enable; base revision for quarantine and disable, so the inverse can restore it). It is untrusted tenant data: adapters pass values as parameters and never build code, queries or templates from it (threats T24, T26, T27).

### 9.4 Ordering
1. Base sort. Steps are sorted by phase, then pointer (Unicode code point order), then kind, then for `settings.set` by `params.property`, except that within phase 4 `entity.add` steps are in Link-target order and within phase 16 `entity.quarantine` steps dependants first (ADR-0075, Q-691); in 0.4.0 (item 7) the quarantine phase is 17 and phase 3 `location.upsert` steps are parent first. The uniqueness key of a step is (kind, pointer), and for `settings.set` (kind, pointer, `params.property`), because each setting is its own step on the section pointer (ADR-0057, Q-51); `seq` is 1..n.
2. Phases: 1 `settings.set`; 2 `component.enable`, `component.configure`; 3 `location.upsert`; 4 `entity.add`; 5 `field.add`, `relation.add`, `option.add`, `binding.add`; 6 `*.set_property`, `field.reorder`, `option.reorder` (derived or not); 7 `role.upsert`; 8 `workflow.upsert`; 9 `approval.upsert`; 10 `report.upsert`; 11 `report.disable`; 12 `approval.disable`; 13 `workflow.disable`; 14 `role.disable`; 15 `binding.disable`, `option.quarantine`, `relation.quarantine`, `field.quarantine`; 16 `entity.quarantine`; 17 `location.disable`; 18 `component.disable`. Additions run before the things that use them; removals run after their users are gone.
3. Split. A hard cycle among forward `entity.add` steps is split when the target adapter states `features.splitLinkCycles` (5.1; else the compile refuses with `CMP-ART-007`): while one remains, the Link field on a cycle with the smallest pointer leaves its `entity.add` definition and is added by a phase 5 `field.add` (pointer order); when appending the moved fields leaves the entity's fields out of Blueprint order, a phase 6 `field.reorder` follows with the Blueprint order.
4. Edges: a field of type `link` whose `target` is another entity of the same phase is a hard edge (target first); a relation (reference, child table, many-to-many), by its `target`, is a soft edge, an ordering preference only, because an adapter does not create inline relations on `entity.add`: soft edges are taken in pointer order and one that would close a cycle is dropped. A self-link, a link to an entity outside the phase and a link into an entity listed in [engine-builtin-entities.json](engine-builtin-entities.json) (its engine type exists before any step) add no edge. The no-edge cases apply to relations as well as to Link fields. Edges, soft-edge dropping and the Kahn order (item 5) are computed from the definitions after the split of item 3, so a Link the split moved to a `field.add` adds no edge.
5. The order is Kahn's algorithm, smallest ready pointer first; phase 16 (17 in 0.4.0) uses the same edges reversed, so it is a reverse-edge sort with pointer ties, not a mirror of the add order. A cycle among quarantined entities, or among the entities an inverse restores (they were quarantined, so their stored types still exist), is broken at the smallest remaining pointer and never split.
6. A reorder in phase 6 runs after the phase 5 additions and before the phase 15 quarantines, so its `order` lists exactly the keys active then: the target keys in target order, then the removed keys (they leave in phase 15, 16 in 0.4.0, without changing the order of the rest). Since 0.2.0, an adapter that speaks 0.2 must check, at plan time and for every `field.reorder` and `option.reorder` (derived or not, in an artifact of any `artifactSchema`), that `order` lists exactly the active keys of the collection when the step runs, each once, and give `blocked` with `definition_conflict` otherwise (ADP-C-072). An adapter that speaks only 0.1 is not bound by this check. `components` sort by id, `skippedOps` by pointer, `postConditions` by id.
7. Backward-only references (since 0.4.0, ADR-0115 Proposed, Q-54, ADR-0086 decision 1). Items 1 to 6 hold with these changes. Rule: every Blueprint element a step names is created by an earlier step of the same artifact, or by no step of it because it exists before the artifact (on the site), or it is an entity listed in engine-builtin-entities.json, even when a later step of the artifact adds it (its engine type exists before any step). The compiler checks these reference classes (the elements a step names that a later step could create): `entity.add`: the component of each binding in its definition and the target of each `link` field; `field.add` of a `link` field and `relation.add`: the target entity; `field.set_property` and `relation.set_property` with property `/target`: the new target entity; `binding.add`, and `binding.set_property` with property `/component`: the component; `location.upsert`: the parent location; `role.upsert`: the entity of each permission and each location of its scope; `workflow.upsert`: the entity, and per transition the approval, the `allowedRoles` and the `notify` roles; `approval.upsert`: the `appliesTo` entity and each step's `approverRole` and `escalateToRole`; `report.upsert`: the entity and the `visibleToRoles`; `entity.set_property` with property `/workflow`: the workflow; the compliance `settings.set` of `/eInvoicing` (or of `/eInvoicing/componentId`): the component its `componentId` names. Two properties that name other elements are not step references, because no adapter persists them (5.1): a role's `homeView` (reports, transitions) and a field's `visibleToRoles`. Other references the Blueprint validator checks (a report's `schedule.deliverTo` roles, a role's `hiddenFields` and `readOnlyFields`, the fields of workflow guards and approval conditions) point to elements that an earlier phase creates, so the phase table orders them backward without a separate check. An adapter may start persisting a property that names another element only after a contract version adds it to this list. Create then link: `entity.add` carries no `workflow` and no `relations` (the schema refuses both); each relation is a phase 5 `relation.add` (pointer order) and the workflow an `entity.set_property` with property `/workflow` in phase 10; the compliance `settings.set` of `/eInvoicing` (or a property below it) is in phase 10 too, after the component it names. A hard Link cycle is split as in item 3 in an inverse too (an inverse that restores a quarantined cycle), so an adapter that lists 0.4.0 states `features.splitLinkCycles` (4.3, 5.1). Phases (schema `$defs.phasesV2`): 1 `settings.set` (except `/compliance` `/eInvoicing`); 2 `component.enable`, `component.configure`; 3 `location.upsert`, parent first (Kahn, smallest ready pointer); 4 `entity.add`, where a Link into a built-in entity is a soft edge (relations have left `entity.add`); 5 `field.add`, `relation.add`, `option.add`, `binding.add`; 6 `*.set_property` except `entity.set_property /workflow`, `field.reorder`, `option.reorder`; 7 `role.upsert`; 8 `approval.upsert`; 9 `workflow.upsert`; 10 `entity.set_property /workflow`, `settings.set` `/compliance` `/eInvoicing`; 11 `report.upsert`; 12 `report.disable`; 13 `workflow.disable`; 14 `approval.disable`; 15 `role.disable`; 16 `binding.disable`, `option.quarantine`, `relation.quarantine`, `field.quarantine`; 17 `entity.quarantine` (dependants first, as item 5); 18 `location.disable` (pointer order, not children first: no adapter persists `parent` yet); 19 `component.disable`. The compiler refuses an artifact that breaks the rule (`CMP-ART-009`). Adapter duty: an adapter that lists 0.4.0 plans and applies each step against the site as the earlier steps leave it (as 5.3 for `features.splitLinkCycles`), restores a retained entity whose definition equals the `entity.add` definition plus the steps detached from it (5.6.3 and 5.6.4), never resolves a reference forward, gives `blocked` with `subject_missing` for a step whose named element does not exist when it runs, and never gives `subject_missing` for a Link or relation into a built-in entity (ADP-C-077).
8. Modules (since 0.5.0, ADR-0187 Proposed). Items 1 to 7 hold with these changes. Phases (schema `$defs.phasesV3`): 1 to 10 as in item 7; 11 `module.enable`, `module.configure`; 12 `report.upsert`; 13 `report.disable`; 14 `module.disable`; 15 to 21 are phases 13 to 19 of item 7, each two later (so `entity.quarantine`, dependants first, is 19). A module names elements of phases 2 to 7 and runs after them; a report may use a module's metrics and runs after the module; on the way out the order is mirrored. Within a phase, modules are in pointer order. No module node names another module, but `marketing` needs `crm` on (BP-MOD-019) and picks its audiences by CRM concept: `crm` comes first in both phases, so while an artifact that switches both off runs, `marketing` is still on for one step after `crm` is off, and an adapter does not refuse `module.disable` for that. Reference classes the compiler adds to those of item 7, for `module.enable` (`definition`) and `module.configure` (`after`): `component` and `timesheets.invoicingComponent`; the entity of each concept in `entities`; the roles in `roles.manage`, `roles.work` and the `visibleToRoles` of views and segments; the locations in `warehouses`. The fields that views and segments name come from phase 5, and a report's metric id names its module by its prefix, so the phases order both and no check of their own is needed. The connector that `channels.*.integration` names is no step reference: connectors never reach the adapter (section 1). Adapter duty: an adapter that lists 0.5.0 holds a module it answers `applied` for in full (5.4; for `module.configure` every setting of `after`); compares `before` with the module the site holds and gives `blocked` with `definition_conflict` when they differ; gives `blocked` with `subject_missing` for a configure or disable of a module that is not on, and for a named element that does not exist when the step runs, `subject_exists` for an enable of a module that is on, and `unsupported_value_type` for a module or setting it cannot build; and keeps all data when it switches a module off or a `module.configure` drops a stage, status, source or reason: the dropped entry is retired, records that hold it keep it, and the undo brings it back (ADP-C-079).

### 9.5 Storage impact and reversibility
`ddlImpact`: `none` (metadata only), `additive` (new nullable storage: `entity.add` always, `field.add`, `relation.add`), `semantic` (type, uniqueness, precision, length or required changes on stored values). There is no destructive value: removal is quarantine with `ddlImpact: none`. `reversible: false` marks a step whose inverse cannot restore the exact prior state (for example a precision reduction); rollback refuses artifacts with such steps and a human handles them.

Module steps (since 0.5.0): `module.enable` and `module.configure` are always `additive`, because a module may need storage of the adapter's own and the artifact cannot say whether this change does; `module.disable` is always `none`. An adapter gives `ok` only under the proof of 5.3; a module step for which it cannot give that proof, one that adds no storage included, is `gated` with `storage_not_additive`. So a storage review is asked for even when only a label changed. `reversible` is false for a `module.configure` whose `before` and `after` differ in one of these, and true for every other module step: the component; a concept binding that `before` has (rebound or removed); the `kind` of a stage both have; the `engineStatus` of a task status both have. Both nodes are in the step, so an adapter can check it.

Ledger, stock and tax: no module step carries a figure the compiler computed. `risk.touchesLedgerOrTax`, and with it `requiresTeamReview`, is true when in either revision a step is on `manufacturing` or on an entity it binds, a module step's `projects` node has `timesheets.billable` true or an `invoicingComponent`, or a module step's component, or a component bound to an entity the module binds, is a ledger or tax component. The schema refuses a `manufacturing` step without both flags.

### 9.6 Inverse
Compiled by the same rules from `invert(diff)` with `kind: inverse`, base and target swapped, `inverse: null`, components of the base revision, post-conditions of the base state. A forward artifact with a base must carry its inverse. An initial build (base null) has none. A derived reorder is emitted for a list in both the forward and the inverse or in neither (the inverse's `derivedFrom` names the inverted ops), so compensation always finds the inverse step at the same pointer; the inverse has the same `artifactSchema` as its forward.

### 9.7 Post-conditions
Checks against the adapter's own export after `reconcile`: `exists`, `quarantined`, `disabled`, `property_equals`, `count_equals` (active elements), `order_equals` (active keys in order). The compiler emits at least one per step subject. For modules (since 0.5.0) `exists` and `disabled` are at `/modules/<key>`, and `count_equals` at `/modules` counts the active modules, 0 when the export has no `modules`.

### 9.8 Content rules
No secrets anywhere (schema denies secret-like keys in `params` and `definition`; the deep check is an `x-validator-rule`). No engine-specific names in steps. No tenant id. Canonical size of the whole artifact at most 1 MiB, at most 500 steps, `params` depth at most 32.

## 10. Proposed additions (not in force; need an ADR on contracts/events.md)
| Proposal | Why |
|---|---|
| Event `blueprint.gate_approved` (data: change_id, plan evidence ref) | `approvals.gateApproved` needs an event id to point at; until it exists the control plane records the gate decision as a `blueprint.change_approved` with the same `change_id` |
| Event `blueprint.apply_started` | Audit trail shows the start of a long apply, not only its end |
| Event `blueprint.recovery_required` | Distinct alert for a blocked site; today it is `blueprint.apply_failed` with `error_code` `recovery_required` |
| Event `engine.site_provisioned` (tenant-scoped) | `tenant.state_changed` is lifecycle, not provisioning |
| Event `engine.members_synced` (data: syncVersion and counts, no names) | Evidence that shadow users match memberships (ADR-0007 drift is a security bug) |
| Blueprint diff schema promoted to `contracts/` | `diffHash` and `risk` depend on a draft (services/blueprint/diff) |
| Component manifest `packageHash` | `components[].packageHash` is optional until then |

## 11. Limits
| Limit | Value |
|---|---|
| Request body, canonical bytes | 2 MiB (`maxRequestBytes`) |
| Artifact, canonical bytes (inverse included) | 1 MiB |
| Steps per artifact | 500 (an adapter may declare fewer per kind with `maxPerArtifact`) |
| Post-conditions per artifact | 1000 |
| Components per artifact | 200 |
| Members per `sync_members` call | 1000 |
| Plan token lifetime | adapter-declared; 900 s proposed |
| Concurrent apply or rollback per site | 1 |
| Idempotency retention | at least 30 days |
Exceeding one gives `limit_exceeded` with `limit`, `allowed`, `actual`; nothing changes.

## 12. Engine invisibility (ADR-0016)
- No response, error, event, export, preview or delta contains an engine name, engine object or table name, storage statement, file path, stack trace or engine-generated id. `adapterId` and `engineTarget` are internal: the gateway strips them from anything customer-facing.
- Customer-facing text is built only from neutral fields (`delta`, error `messageKey`, Blueprint labels) by our services.
- Plan evidence with storage statements is internal (`evidenceRef`), for engineers with engine access.

## 13. Mapping to the existing change engine
| Contract | Existing code (apps/engine/change_engine/change_engine) | Gap for BPL-007 and BPL-012 |
|---|---|---|
| Stages acquire, inspect, prepare, execute, reconcile, finalize | `guarded_apply/schema_reconciler.py` stages ACQUIRE, INSPECT, PREPARE, APPLY, RECONCILE, FINALIZE | Exists per single unit (one field); must run per artifact under one lock with a step journal; add `compensate` |
| Outcome statuses | APPLIED, REJECTED, FAILED_CLEAN, RECOVERY_REQUIRED, REVISION_CONFLICT (to `rejected` with `base_revision_mismatch`) | add `compensated`, `already_applied`, `in_progress` |
| Plan gate | `ddl_plan_gate.py`: approves only one additive column statement | Becomes per-step `ok`; anything else `gated` (was "queue for controlled admin deployment") |
| Guardrails | `safety_guardrails.py` (protected doctypes, fields, allowed properties, additive field subset) | Map to `protected_subject`, `unsupported_value_type`, `unique_or_index` |
| Idempotency | key + canonical payload hash, `IdempotencyConflictError` | Scope to tenant and operation; 30-day retention |
| `field.add`, `field.set_property`, `field.quarantine` | custom field deploy, property-setter engine, soft quarantine in `rollback_engine.py` | Restore rule (5.6) is new |
| `workflow.upsert`, `workflow.disable` | `workflow_engine.py` (validated state machine, baseline snapshot) | Input from Blueprint node, not the prototype format |
| `report.upsert`, `report.disable` | `report_engine.py` | Same |
| `role.upsert`, `role.disable`, `approval.*`, `entity.*`, `relation.*`, `option.*`, `binding.*`, `location.*`, `component.*`, `settings.set` | none; role and permission objects are on the guardrail locked list | Report `unsupported` in capabilities until built (ERP-008 for roles); runtime policies persist per site first (CE-SEC-003) |
| `sync_members` | none | New (ERP-008, ADR-0007) |
| `export_config`, `preview` predicted export | `schema_extractor.py` (compact schema only) | New |
Existing role-based checks inside the module (`AUTHORIZED_ROLLBACK_ROLES`, governance roles) are engine-side defence in depth; they do not replace 4.2.

## 14. Conformance
Any adapter (the fake in `services/blueprint/adapter`, the real one in `apps/engine`) must pass every item. "No effect" means no change to engine data: `export_config` hash, `retained`, `site_status` and every stored value (`data_probe`) are unchanged. The audit record and the events that record the refusal itself are not effects: they are allowed and required, exactly as the 8.2 table lists them for the case (none, one `permission.denied`, or one `blueprint.apply_failed`); any other event is an effect. The suite uses the three sample artifacts plus fixtures it derives from them, and the harness hooks in 15.1.

Envelope, security, invisibility
- ADP-C-001 Every response of every operation validates against that operation's schema (ok or error branch).
- ADP-C-002 An `input` with any key the schema does not define (for example `tenantId`, `roleIds`, `caller`, `password`) gives `invalid_request` with `details.fields`, no effect.
- ADP-C-003 A missing or invalid `context` gives `invalid_request`, no effect.
- ADP-C-004 A `contractVersion` with another major.minor gives `unsupported_contract_version` with `details.supported`, no effect.
- ADP-C-005 Every error has `messageKey` = `errors.adapter.<code>` and only the allowed `details` keys; `retryable` matches section 6.
- ADP-C-006 No serialised response, error, event or export in the whole suite matches the denylist: `(?i)frappe|erpnext`, `Traceback`, `(?i)\b(alter|drop|create)\s+table\b`, `(?i)\bselect\s.+\bfrom\b`, `\.py\b`, `/home/`, `/var/`, plus markers the adapter's owner adds. The values of `adapterId` and `engineTarget.adapter` are excluded from the scan (internal ids, section 12).
- ADP-C-007 After any operation in tenant A, `export_config`, `retained` and `site_status` of tenant B are unchanged.
- ADP-C-008 Rollback in tenant B with an artifact applied only in A fails (`artifact_not_found`, `blueprint_mismatch` or `rollback_not_possible`), no effect; as an outcome `rejected` with one `blueprint.apply_failed` in tenant B, as an `ok: false` envelope with no event.
- ADP-C-009 Any operation except `capabilities`, `health` (platform) and `provision_site` for a tenant without a site gives `tenant_not_found` or `site_not_ready`.
- ADP-C-010 Each operation called by a service not allowed in 4.2 gives `permission_denied`, no effect, exactly one `permission.denied` event and no other event.
- ADP-C-011 `apply` or `rollback` on a production site with `onBehalfOf` null or of kind agent gives `permission_denied`; support without `supportGrantId` gives `invalid_request`.
- ADP-C-012 Changing `onBehalfOf.roleIds` alone never changes the result of a configuration operation.

Capabilities and site
- ADP-C-013 `capabilities` lists every artifact step kind exactly once, sorted, its `exportedProperties` keys are exactly the 5.1 list, and two calls return byte-identical results.
- ADP-C-014 `provision_site` on an absent site reaches `ready` with the requested `engineTarget`, `siteClass`, `blueprintId` and `applied: null`.
- ADP-C-015 `provision_site` replay with the same key returns `replayed: true`; a new key with the same parameters creates no second site.
- ADP-C-016 `provision_site` with another `engineTarget` or `blueprintId` for an existing site gives `site_exists_different_target`.
- ADP-C-017 `plan`, `preview`, `apply`, `export_config` on a `provisioning` or `failed` site give `site_not_ready`.

Artifact checks (plan, preview, apply, rollback)
- ADP-C-018 One byte changed in any hashed part of the artifact gives `artifact_integrity_failed`; so does an `artifactId` that does not match the hash.
- ADP-C-019 A schema-invalid artifact gives `invalid_request`.
- ADP-C-020 An unknown `artifactSchema` gives `unsupported_contract_version`.
- ADP-C-021 `engineTarget.adapter` not equal to `adapterId` (other than the engine adapter's legacy alias in section 16, item 12), or a `versionSet` not supported or not the site's, gives `unsupported_engine_target`.
- ADP-C-022 `blueprint.id` not the site's gives `blueprint_mismatch`.
- ADP-C-023 `blueprint.base` not equal to `site.applied.revision` gives `base_revision_mismatch`.
- ADP-C-024 An artifact over a section 11 limit gives `limit_exceeded` with `limit`, `allowed`, `actual`.

Plan and preview
- ADP-C-025 `plan` and `preview` have no effect, and repeated calls return identical `verdict`, `steps`, `storage`, `siteConfigHash`, `predictedExportHash` and `delta`.
- ADP-C-026 `plan.steps` has one entry per artifact step in `seq` order; each `ddlImpact` is not lower than the artifact's.
- ADP-C-027 The verdict follows 5.3 exactly from the dispositions.
- ADP-C-028 A step kind listed `unsupported` gives disposition `unsupported` and verdict `rejected`; `gated` kinds give at least `gated`.
- ADP-C-029 A `semantic` step is never `ok`; an `additive` step is `ok` only for a single nullable, non-unique, unindexed addition.
- ADP-C-030 A step on a protected subject (adapter fixture list, at least one ledger and one identity object) is `blocked` with `protected_subject`.
- ADP-C-031 A site in `recovery_required` gives verdict `rejected` with `recovery_required`.
- ADP-C-032 With `features.previewPredictsExport` true, `exportHash` after a successful apply equals `predictedExportHash` from before it (the fake must set the feature true).
- ADP-C-033 `preview.delta` contains only neutral change kinds and pointers.

Apply
- ADP-C-034 `apply` with a missing, foreign-artifact, foreign-tenant or expired `planToken` gives outcome `rejected` with `plan_token_invalid`, no effect, one `blueprint.apply_failed`.
- ADP-C-035 `apply` after the configuration changed since `plan` (another artifact applied) gives outcome `rejected` with `plan_token_invalid`, no effect, one `blueprint.apply_failed`.
- ADP-C-036 `apply` for a `needs_gate_approval` plan without `gateApproved`, or with `requiresTeamReview` and no `teamReviewed`, gives outcome `rejected` with `approval_missing`, no effect, one `blueprint.apply_failed`.
- ADP-C-037 `apply` for a `rejected` plan gives outcome `rejected` with `plan_rejected`, `stepSeq` and `reasonCode`, no effect, one `blueprint.apply_failed`.
- ADP-C-038 Applying each sample in order (add field, remove field; add workflow state) gives `applied`, every step `applied`, every post-condition passed, `site.applied` = artifact and target revision, `exportHash` equal to a fresh `export_config`.
- ADP-C-039 Replay with the same key and input returns the stored outcome with `replayed: true`, no second effect, no second event.
- ADP-C-040 The same key with different input gives `idempotency_conflict` in the `ok: false` envelope (5.6.1), no effect, no event.
- ADP-C-041 A new key for an artifact the site already holds gives `already_applied`, no effect, no event.
- ADP-C-042 Two concurrent applies on one site: exactly one runs; the other gets `concurrent_change` with `retryAfterMs` in the `ok: false` envelope, and no event.
- ADP-C-043 Fault at step k: steps before k are `compensated`, status `compensated`, `site.applied` unchanged, export hash equal to before, one `blueprint.apply_failed`.
- ADP-C-044 Fault in a post-condition: status `compensated`, error `postcondition_failed` with `postConditionId`.
- ADP-C-045 Fault during compensation: status `recovery_required`; site state `recovery_required`; later `apply` and `rollback` give `recovery_required`.
- ADP-C-046 Fault in `prepare`: status `failed_clean`, no effect except the audit record and one `blueprint.apply_failed`.
- ADP-C-047 Deadline expiry during `execute`: no partial state; a retry with the same key returns `in_progress` or the final outcome; `execution_journal` shows no step run twice.
- ADP-C-048 After the remove-field sample, the field is not in `export`, is in `retained` as `quarantined`, and a value written to it before is readable after restore.
- ADP-C-049 Re-adding a quarantined field with the same definition restores it with its data; with a different definition, plan gives `blocked` with `definition_conflict`.
- ADP-C-050 No operation in the suite removes stored data: `data_probe` values survive, `dropped_data` is empty, and `plan_evidence` for every plan in the suite contains no drop statement.

Rollback
- ADP-C-051 Rollback of the latest applied artifact gives `applied` with `operation: rollback`, `artifactId` = the inverse's, `site.applied` = the artifact applied before the forward one (its id, and revision = forward base), and an `exportHash` byte-identical to the one before the forward apply.
- ADP-C-052 Rollback of an artifact that is not the latest applied gives outcome `rejected` with `rollback_not_possible` (`not_latest`), no effect, one `blueprint.apply_failed`.
- ADP-C-053 Rollback of an artifact with `inverse: null` or `irreversibleSteps` above 0 gives outcome `rejected` with `rollback_not_possible`, no effect, one `blueprint.apply_failed`.
- ADP-C-054 A forward artifact whose embedded inverse was altered gives `artifact_integrity_failed`.
- ADP-C-055 Rollback replay and key conflict behave as ADP-C-039 and ADP-C-040.
- ADP-C-056 A successful rollback emits one `blueprint.rolled_back` with `change_id` = forward artifact id and `revision` = base revision.

Export
- ADP-C-057 Two `export_config` calls return byte-identical canonical `export`; `exportHash` = sha256 of those bytes.
- ADP-C-058 Two fresh sites that receive the same artifacts in the same order have equal `exportHash`.
- ADP-C-059 `export` holds only `exportedProperties` per kind, no timestamps or engine-generated ids, element arrays sorted by id except the order-significant collections in 5.8.
- ADP-C-060 For the sample sequence, the real adapter's `exportHash` after each step equals the fake's (required at BPL-027, reported from BPL-012).

Members
- ADP-C-061 `full` sync creates active shadow users with exactly the listed roles and disables unlisted ones; counts match.
- ADP-C-062 `delta` sync changes only the listed members.
- ADP-C-063 A `syncVersion` not above the last gives `stale_sync_version`, no change; replay with the same key returns the stored result.
- ADP-C-064 An unknown or inactive role gives `unknown_role` and no member changes.
- ADP-C-065 Shadow users cannot authenticate and receive no email (harness auth probe; fake asserts no credential is stored).
- ADP-C-066 A disabled member's shadow user cannot act (harness action probe).

Events, health, determinism
- ADP-C-067 Each terminal apply or rollback emits exactly the events of 8.2, once; `outcome.eventIds` lists them; no event `data` contains a tenant id.
- ADP-C-068 `health` validates; for a tenant without a site it gives `site_not_ready` or `tenant_not_found`.
- ADP-C-069 Production builds expose no fault hooks: the hooks are absent from `capabilities` and calling them fails.
- ADP-C-070 Every changing call writes exactly one audit record whose `auditId` is the response's; reads also write one.
- ADP-C-071 Fault at step k of an initial build: status `compensated`, the active export equals the pre-apply export, every element the executed steps created is in `retained` (quarantined or disabled), and `execution_journal` shows steps k-1 down to 1 with phase `compensate` (5.6.2).
- ADP-C-072 (since 0.2.0) An adapter lists artifact schema `0.2.0` exactly when it lists a 0.2 contract version. If it does, a `field.reorder` whose `order` omits an active key or names a key that is not active is `blocked` with `definition_conflict` and verdict `rejected` (a key named twice is refused earlier as `invalid_request`, the schema's `uniqueItems`), and a permutation of the active keys is not blocked. If it does not, an artifact with `artifactSchema` 0.2.0 gives `unsupported_contract_version`, no effect. An adapter that lists both: a request with contract `0.1.x` and an artifact of schema `0.2.0`, or contract `0.2.x` and an artifact of schema `0.1.0`, gives `unsupported_contract_version`, no effect.
- ADP-C-073 (since 0.2.1; adapters that state `features.splitLinkCycles`, which since 0.4.0 includes every adapter that lists artifact schema 0.4.0) For an artifact with a split Link cycle (initial or incremental, and since 0.4.0 an inverse that restores a quarantined Link cycle with a split, 9.4 item 7): `plan` gives no `subject_missing` for the split steps; a fault after the split steps ran (for example at `reconcile`), at a split `field.add` or at its `field.reorder` gives status `compensated` and the pre-apply export, and a retry of the same artifact then plans without `definition_conflict` and applies; after the split entities are quarantined (a forward removal or a rollback), the identical split re-add plans without `definition_conflict` and applies to the same export sections (5.6.3).
- ADP-C-074 (since 0.3.0) An adapter lists artifact schema `0.3.0` exactly when it lists a 0.3 contract version; a request with contract `0.3.x` and an artifact of schema `0.1.0` or `0.2.0`, or contract `0.1.x` or `0.2.x` and an artifact of schema `0.3.0`, gives `unsupported_contract_version`, no effect. For `plan`, `preview`, `apply` and `rollback` alike: a 0.3.0 artifact whose component (forward or embedded inverse) has `certificationLevel` `draft` on any site, or `tested` or `reviewed` on a `production` site, gives `component_not_eligible` with `details.pointer` naming that entry and no other details key, no effect, no event; the same artifact with every level allowed for the site's class passes this check (4.4).
- ADP-C-075 (since 0.3.0; SHOULD for 0.3.0, MUST for the real adapter from ERP-046) On a `production` site, an artifact of schema `0.1.0` or `0.2.0` gives `component_not_eligible`, no effect (4.4). For `plan`, `preview`, `apply` and `rollback` alike: `details.pointer` exactly `/components`, no effect, no event. The suite runs it when the harness's `requires_binding()` (15.1) is `True`. The fake meets it when built with `require_binding=True`; its default build keeps accepting pre-binding artifacts so the existing suite, which uses 0.1.0 samples on production sites, keeps running. The whole suite cannot pass with `requires_binding()` `True` (its setup, testkit `provision` and `site_at_rev1`, applies 0.1.0 samples to production sites), so ERP-046 proves this item with two runs, chosen over a testkit that switches to bound samples because that would rewrite most of the suite: (1) the whole suite against a test build of the engine adapter with the refusal switched off and `requires_binding()` `False`, where ADP-C-074 and ADP-C-076 run in full; (2) only the ADP-C-075 cases (pytest `-k adp_c_075`) against a build that refuses, with `requires_binding()` `True`. The production build is the refusing one; the switch exists in test builds only (ADP-C-069). Run (2) therefore also checks the harness's `without_test_hooks()` instance (15.1), with every response under the suite's response checks: it returns `True` from `requires_binding()` and refuses the same way, a schema `0.1.0` artifact and, when the adapter lists it, a schema `0.2.0` one, so a refusal that only a test build carries fails the run. The run trusts the harness to build that instance with the production configuration; it does not prove it. Run (2) is a selection, not a skip (15.1). Until the engine adapter lists a 0.3 contract version, ADP-C-074 to ADP-C-076 on it end at `unsupported_contract_version`, so a green suite proves the binding on the fake only and is not evidence of the binding on the engine adapter.
- ADP-C-076 (since 0.3.0) For `plan`, `preview`, `apply` and `rollback` alike: a 0.3.0 artifact whose `components` ids (forward, or of the embedded inverse) are not unique, or not in ascending order, gives `invalid_request` with `details.fields` exactly `["/components"]` (or `["/inverse/components"]`), no effect, no event; this holds even when every level is allowed for the site's class, and it is checked before any level of the artifact or its inverse, so no entry can shadow another (4.4).
- ADP-C-077 (since 0.4.0, ADR-0115 Proposed) An adapter lists artifact schema `0.4.0` exactly when it lists a 0.4 contract version; mixed pairs give `unsupported_contract_version`, no effect. A 0.4.0 initial build of the sample Blueprint plans with no `subject_missing` and applies, and its export equals the export of the 0.3.0 build of the same Blueprint. A 0.4.0 artifact edited so that an `entity.set_property /workflow` names a workflow no earlier step creates and the site lacks (integrity recomputed by the harness) gives `blocked` with `subject_missing` for that step and verdict `rejected`, no effect. `capabilities` that list artifact schema 0.4.0 state `features.splitLinkCycles` true (4.3). A Link or relation into an entity listed in engine-builtin-entities.json is never `subject_missing`, even when a later step of the artifact adds that entity. A fault after a detached `relation.add` or link step ran gives `compensated` and the pre-apply export, and the retry applies. A rollback of a 0.4.0 change that added an entity with relations and a workflow, then a re-apply of the same artifact, plans without `definition_conflict` or `subject_exists` and applies to the same export; so does the identical re-add after that entity was quarantined by a forward removal (5.6.4). Not yet in the suite: no adapter lists 0.4.0 (the fake and the engine adapter take it up in their own rows).
- ADP-C-078 (since 0.4.2, Q-968) A step of a kind the adapter supports that it cannot build in full gives `blocked` at `plan` with the reason code 5.4 gives it (`unsupported_value_type` in the tested case), and its `apply` gives outcome `rejected` (`plan_rejected`, that reason) with no effect and one `blueprint.apply_failed`; a step the adapter applies, it holds in full, as its `exportedProperties` list it (5.1), apart from the settings on its own list that 5.4 lets it answer `applied` (Q-961). Tested with one case, an inline list on the example's sales order that no engine mapping names; two outcomes pass (5.4): blocked, or applied with the export listing the relation's `id`, `target` and `kind` as the step gave them. The suite runs it whatever contract version the adapter lists. A green run proves nothing about a write on an engine: an adapter whose export reads its own record passes the second outcome while writing nothing there. The engine adapter without the engine part of BPL-033 does exactly that (it answers `applied`, writes nothing for the list, and its export lists it); with that part it blocks the list, which its own tests in `apps/engine` check, not this suite.
- ADP-C-079 (since 0.5.0, ADR-0187 Proposed) An adapter lists artifact schema `0.5.0`, the `module.*` kinds and the `exportedProperties` key `module` exactly when it lists a 0.5 contract version; mixed pairs give `unsupported_contract_version`, no effect. For each of the three module samples, on a site at its base revision: `plan` gives each `module.enable` and `module.configure` at least `gated` unless the adapter proves the storage addition (9.5); after `apply` the module is in `export.sections.modules` with the properties the adapter lists, or in `retained` as `disabled` and out of the export; a rollback gives the export from before, byte for byte. A `module.configure` whose `before` is not what the site holds is `blocked` with `definition_conflict`. A record that holds a stage a configure dropped, or an entity's record of a module switched off, keeps its values (`data_probe`), and they are readable after the undo. A fault at a module step gives `compensated` and the export from before. Not yet in the suite, except the lists of kinds and keys (ADP-C-013): no adapter lists 0.5.0.

## 15. How the two sides build in parallel
| | Eldon (compiler side) | Partner (engine side) |
|---|---|---|
| Builds | `services/blueprint/adapter`: in-memory fake adapter implementing every operation, and the conformance suite (pytest), parametrised by an `AdapterHarness` (15.1) | `apps/engine` real adapter (BPL-012, ERP-012) and apply with preview, plan gate and rollback (BPL-007) |
| Proves with | fake passes the whole suite; compiler (BPL-004) output validates and applies on the fake | real adapter passes the same suite against a real bench |
| Joins at | BPL-027: compile the trading fixture and apply it through the real adapter; ADP-C-060 |

### 15.1 Harness
`AdapterHarness` is the only door the suite uses; it never imports adapter internals. Every method is required: a harness without one fails the tests that need it, and a run with any skipped test is not a pass. Methods marked "test builds" are absent from production builds (ADP-C-069).

| Method | Semantics |
|---|---|
| `call(operation, context, input) -> response` | One adapter call, exactly as the platform makes it |
| `fault(stage, step_seq=None, post_condition_id=None, during_compensation=False)` (test builds) | Arms one fault, consumed by the next matching apply or rollback. Stages: `prepare`, `execute` (at `step_seq`), `reconcile` (`post_condition_id`, or any when null), `finalize`, `deadline` (the deadline passes during `execute` at `step_seq`: the adapter finishes or compensates the artifact, the call returns `timeout`, and a retry with the same key returns the stored outcome). `during_compensation=True` also makes the compensation that follows fail |
| `data_probe(pointer, value=None, tenant_id=None)` | Writes `value` (when not null) to the stored data of the field at `pointer` and returns what is stored (quarantine and no-data-loss tests) |
| `auth_probe(member_ref, tenant_id=None)` | `{exists, canAuthenticate, emailSent}` for a shadow user |
| `action_probe(member_ref, tenant_id=None)` | `{allowed}`: whether the shadow user can act on the tenant's behalf |
| `events()` | Every event the adapter handed to the producer, in order, with `eventId`, `type`, `data` |
| `reset()` | Empty adapter: no sites, events, audit records or journal |
| `on_lock_held(callback)` (test builds) | Runs `callback` once while the next apply or rollback holds the site lock (ADP-C-042) |
| `advance_time(seconds)` (test builds) | Moves the adapter clock forward; used for plan token expiry (ADP-C-034) |
| `set_site_state(tenant_id, state)` (test builds) | Puts an existing site in `provisioning` or `failed` (ADP-C-017) |
| `audit_log()` | The internal audit records (8.1), each with at least `auditId` (ADP-C-070) |
| `dropped_data()` | Pointers whose stored data any operation removed; must stay empty (ADP-C-050) |
| `plan_evidence(evidence_ref, tenant_id=None)` | The adapter's own internal plan evidence for a `plan` result's `evidenceRef`: the list of storage statements that apply would run, as the adapter recorded it at plan time (not produced by the harness). Unknown ref: an error, never an empty list. Read only by the suite; never returned through `call` (section 12) (ADP-C-050) |
| `execution_journal()` | The durable step journal of 5.6, across all operations, in the order steps ran: `{artifactId, seq, phase}` with `phase` `execute` or `compensate`, one entry per step actually run (a step that failed before taking effect is not listed). It is read from the adapter's journal, not reconstructed from exports, so it is independent proof that no step ran twice (ADP-C-047, ADP-C-071) |
| `without_test_hooks()` | A fresh instance built with the production configuration, with every "test builds" method absent or failing (ADP-C-069); when `requires_binding()` is `True` it must also refuse pre-binding artifacts on production (ADP-C-075 run (2)) |
| `requires_binding()` (since 0.3.0) | Whether the adapter refuses a pre-binding artifact (schema `0.1.0` or `0.2.0`) on a `production` site (4.4). The one method with a default: `False` on the base harness, so a harness that predates 0.3.0 passes unchanged. When `True`, the suite runs ADP-C-075 on `plan`, `preview`, `apply` and `rollback`; when `False`, it checks that no such refusal happens. From ERP-046 the real adapter's production build refuses; its harness returns `True` for that build in the ADP-C-075 run and `False` for the test build with the refusal off that runs the whole suite (the two runs of ADP-C-075); when `True`, run (2) also checks the `without_test_hooks()` instance, which must report `True` and refuse the same way |

### 15.2 The compiler side must not assume
- That the real adapter supports every step kind: read `capabilities` and expect `unsupported`.
- That plan gives `auto_approved`: most storage changes are `gated` on the real engine.
- Timings, or that apply is fast enough to be synchronous.
- That export elements carry properties beyond `exportedProperties`, or that labels round-trip unless listed.
- That the fake's internal state shape means anything; only responses count.

### 15.3 The engine side must not assume
- That an artifact is trustworthy because the control plane sent it: verify hash, schema, versions, base, every time.
- That `approvals` references are checked elsewhere for presence; it must refuse when one is missing. (Their truth is the control plane's.)
- Any tenant, role or user from `input` or from the artifact.
- That `definition` values are safe to place in code, queries, templates or engine object names.
- That the compiler orders or coalesces correctly: re-check the order rules and reject a malformed artifact.
- That rollback is only called after success, or only once.

### 15.4 Both must not assume
That the other side has shipped: each tests only against the contract, the samples and the suite. A contract change is an ADR and a version bump, then both sides update.

## 16. Open questions (not decided here)
1. Service authentication between our services and the adapter (mutual TLS or signed tokens) and who issues the identities. Needs INF and SEC input.
2. Whether `apply` takes a full site backup before `prepare` for production sites, or relies on per-step journals only.
3. Exact `exportedProperties` property lists per kind (the key names are fixed in 5.1 since 0.1.2), and whether all label locales round-trip through the engine (affects ADP-C-032 and ADP-C-060).
4. Gate approval event: add `blueprint.gate_approved` (section 10) or reuse `blueprint.change_approved`.
5. Whether `semantic` changes (for example making a field required with existing empty values) are ever allowed in 0.1.0 or always blocked.
6. Who maintains the protected-subject list neutrally (it is engine-specific today, in `safety_guardrails.py`).
7. Quarantine retention and purge: per tenant or platform default (change-engine open question 2); purge is not an adapter operation yet.
8. Signing keys for `integrity.signature`: who holds them, rotation, and whether the adapter verifies in 0.1.x.
9. Whether `settings.set` for compliance (country, VAT number, currency, fiscal year) is ever applied by this path after go-live, or only at initial build.
10. Engine requirements for shadow users (whether the engine needs an email-like user name) are UNVERIFIED; the adapter must generate internal names that are not personal data.
11. Whether location elements (branches, warehouses) are engine configuration or business records.
12. RESOLVED (Q-53, BPL-047): `change_engine` is the canonical adapter id. An adapter reports it as `adapterId`, and the example Blueprint and the sample artifacts use it in `engineTarget.adapter`, so the engine's own name never appears in an artifact (ADR-0016). The id is still internal and stripped by the gateway. The engine adapter still accepts `frappe` as a legacy input alias until ADR-0086 is Accepted, so artifacts and sites stored before the rename keep working; it stores and reports only `change_engine`. The fake adapter and the conformance suite are canonical-only and need no alias.

## 17. Assumptions and unverified points
- Engine behaviour (implicit commits on storage changes, how impersonation and site context work) is UNVERIFIED until ERP-001 and CE-SEC-005.
- The bpdiff diff format is a draft (services/blueprint/diff); `diffHash` and `risk` follow its 0.1.0 output.
- Default deadlines and limits are proposals, UNVERIFIED until ERP-002.
- The approval event ids are recorded, not verified, by the adapter; the control plane is trusted for them over the authenticated service channel.

## 18. Changes
- 0.1.2 (patch, clarifications from the PR 56 review; open-questions Q-36 to Q-40): "no effect" means no change to engine data, and refusal events are listed per case (14, 8.2); operation record created when `acquire` succeeds (5.6.1); compensation of an initial build (5.6.2); `site.applied` after rollback (5.7); `exportedProperties` key names (5.1); harness extensions in 15.1; ADP-C-071 added.
- 0.1.3 (patch, ADR-0057 Q-51 and Q-52, BPL-037): step uniqueness for `settings.set` is keyed on (kind, pointer, `params.property`); 9.3 names `i18n.labelOverrides` as a `settings.set` source. Compiled-artifact schema `x-validator-rules` text aligned; no schema field changed, so `artifactSchema` stays 0.1.0 (text-only clarification, no shape change; bumping it would invalidate the `artifactSchema` const and the `$id` refs the adapters pin).
- 0.2.0 (minor, ADR-0072, BPL-045, Q-627; supersedes the unreleased 0.1.4 draft of #348): derived reorder step (9.3, 9.4, 9.6); element keys named in 9.3 (options by `value`); a new MUST for adapters that speak 0.2: the active-key check on every reorder (9.4), with ADP-C-072; artifact schema `0.2.0` listed exactly when a 0.2 contract version is (4.3). An adapter that speaks only 0.1 stays a conforming 0.1 adapter and refuses 0.2.0 artifacts; callers on 0.1 keep working with an adapter that lists both. Compiled-artifact schema 0.2.0 (minor, additive): optional `step.derivedFrom`, empty `sourceOps` only with it, `artifactSchema` 0.1.0 or 0.2.0 (0.2.0 required when a step has `derivedFrom`, and an embedded inverse has the same `artifactSchema` as its forward); its `$id` and the four engine-adapter request schemas that reference it move to `compiled-artifact:0.2.0`. Since the compiler cannot see site history, every add to a field or option list of a kept parent now carries a derived reorder, so those artifacts are 0.2.0 and an adapter on 0.1 refuses them until it speaks 0.2 (ADR-0072 point 5). Option steps now carry an `order_equals` post-condition on the option list (keyed by `value`) even in 0.1.0 artifacts, so for an artifact with an option step `postConditions`, `contentHash` and `artifactId` change from earlier compiler output; steps do not (RULES 42 review of #348). Mixed contract and artifact versions are refused (4.3, ADP-C-072).
- 0.2.1 (patch after 0.2.0, ADR-0075, BPL-051, Q-691; changes behaviour, so it is versioned although the major is 0): 9.4 orders phase 4 `entity.add` by Link target and phase 16 `entity.quarantine` dependants first; only `link` fields into new custom entities are hard edges, relations are soft, entities in [engine-builtin-entities.json](engine-builtin-entities.json) (new, 0.1.0, Q-722) add no edge; a hard cycle is split into a later `field.add` (and `field.reorder`) that repeat the `entity.add`'s `sourceOps` (9.3); new optional `features.splitLinkCycles` (5.1): only an adapter that states it plans in step order (5.3) and compensates and restores a split (5.6.3, ADP-C-073), and the compiler splits a cycle only for it (else `CMP-ART-007`); the fake states it, the real adapter does not yet (Q-722). Step order and content hashes change for Blueprints whose new entities link each other; compiled-artifact `x-validator-rules` text aligned. This change alters no artifact shape, so it leaves `artifactSchema` as it is (the compile emits 0.1.0, or 0.2.0 where 0.2.0 applies, 4.3).
- Unversioned note (BPL-047, Q-53, ADR-0086 Proposed): `change_engine` is the canonical `adapterId` and `engineTarget.adapter` value (section 16, item 12); ADP-C-021 excepts the engine adapter's legacy `frappe` alias until ADR-0086 is Accepted. The version stays 0.2.1: the id is internal and stripped by the gateway (section 12), no schema or wire shape changes, and the alias keeps artifacts and sites stored before the rename working, so no caller breaks.
- 0.3.0 (minor, ADR-0106, BPL-086, Q-297): component certification binding. Compiled-artifact schema 0.3.0 (its `$id` and the four request schemas move to `compiled-artifact:0.3.0`): every `components[]` entry carries `certificationLevel` and `manifestDigest`, required in 0.3.0 and absent in 0.1.0 and 0.2.0; 0.3.0 may carry derived reorders; the compiler emits 0.3.0, for forward and inverse artifacts, for every production compile and for a sandbox compile whose target adapter lists 0.3.0 (`compile_blueprint(..., artifact_schemas=...)`), else the pre-binding shape; a production compile for an adapter without 0.3.0 is refused (`CMP-ART-008`). New error `component_not_eligible` (6) and the adapter eligibility check (4.4) on `plan`, `preview`, `apply` and `rollback`, embedded inverse included; version pairing extended to 0.3 (4.3); ADP-C-074 to ADP-C-076 and the harness extension `requires_binding()` (15.1); ERP-046 proves ADP-C-075 with two runs (a whole-suite run with the refusal off in a test build, and an ADP-C-075 run against the refusing build), and until the engine adapter lists 0.3 the green suite proves the binding on the fake only. The fake lists contract 0.3.0 and artifact schema 0.3.0 next to the older pairs. The three 0.1.0 sample artifacts are kept unchanged as pre-binding samples for the real adapter (which speaks 0.1 until ERP-046); 0.3.0 samples are added beside them. `error.schema.json` keeps its `$id` 0.1.0 and gains the enum value with this contract version. Stated limit: the content hash is not authentication (4.4, 9.1).
- Unversioned note (BPL-086, ADR-0106 Proposed): ADP-C-075 run (2) also checks the harness's `without_test_hooks()` instance (schema 0.1.0 and, when listed, 0.2.0), so the production-like instance is shown to refuse; that it is built with the production configuration stays the harness's duty. The version stays 0.3.0: no schema, error or wire shape changes; it only tightens how ERP-046 proves an existing item.
- 0.4.0 (minor, ADR-0115 Proposed, BPL-047, Q-54, ADR-0086 decision 1): backward-only step references. Compiled-artifact schema 0.4.0 (its `$id` and the four request schemas move to `compiled-artifact:0.4.0`): 0.3.0 plus a second phase table (`$defs.phasesV2`, 19 phases: approvals before workflows, a link phase 10 for `entity.set_property /workflow`, removals mirrored), `entity.add` without `workflow` or `relations`, the detached steps repeating the `entity.add`'s `sourceOps` (9.3), locations parent first (9.4 item 7); 0.1.0 to 0.3.0 keep `$defs.phasesV1`. The compiler emits 0.4.0 only for a target adapter that lists it (`compile_blueprint(..., artifact_schemas=...)`), checks the rule and refuses with `CMP-ART-009`, and refuses (`CMP-ART-007`) an adapter that lists 0.4.0 without stating `features.splitLinkCycles`; every other compile is byte-identical to 0.3.0. Version pairing extended to 0.4 (4.3); ADP-C-077 added, not yet run: no adapter lists 0.4.0 yet.
- 0.4.1 (patch, ADR-0171 Proposed, BPL-025; asked for by ERP-022): `recovery_required` also covers a site whose saved copy of the state is damaged, returned before an operation record exists (5.2, 5.6, 5.6.1, 5.6.5, 6, 7, 8.2). 5.6.5 says what damaged means, gives the one order of the checks (4.2, 5.3) and names a known limit, a copy that is gone (Q-1000, answered by both founders, not built yet). A patch by the answer of both founders (Q-1001). 5.3 now gives the order that ADP-C-020 and the adapters already have, versions before schema and integrity, and names the limits, the engine target and the eligibility check in it. The adapter may repair a damaged copy at a site that the store holds from the store's own record, and a blocked site stays blocked (5.6.5; Q-1011, answered by both founders, not built in full yet). The same code, still not retryable. No schema, wire shape or conformance item changes, and a request that states 0.4.0 is accepted as before (4.3).
- 0.4.2 (patch, ADR-0180 Proposed, BPL-033, Q-968: Eldon's side on his general word, not point by point; the lines that go further than Q-968 are open for a founder, ADR-0180): 5.4 says what an adapter blocks and with which reason code, the one exception both founders allowed in Q-961 option 1 (settings on the adapter's own list, shown in the plan; not built: no plan carries the list yet), and one case, lists on an entity mapped to a built-in engine record; ADP-C-078 added. The example Blueprint's sales order list now points to a new `sales_order_line` child entity, as the golden-path mapping names it (it pointed to `item`), so the six compiled samples that start from that Blueprint carry new revision and diff hashes and are sealed again, and the suite's golden export hashes change. No schema, error code or wire shape changes, and a request that states 0.4.0 or 0.4.1 is accepted as before (4.3).
- 0.5.0 (minor, ADR-0187 Proposed, BPL-061): module steps. Compiled-artifact schema 0.5.0 (its `$id` and the four request schemas move to `compiled-artifact:0.5.0`): 0.4.0 plus the step kinds `module.enable`, `module.configure` and `module.disable`, the subject kind `module` and a third phase table (`$defs.phasesV3`, 21 phases); 0.1.0 to 0.4.0 keep their tables and carry no module step. Version pairing extended to 0.5 (4.3); the kinds and the `exportedProperties` key `module` are listed with 0.5.0 only (5.1), so no adapter that exists today changes its answer; switched-off modules follow the restore rule (5.6); optional `modules` in the export (5.8; `export-config` and `capabilities` keep their `$id` 0.1.0); steps, order, reversibility and ledger rule (9.3 to 9.5, 9.7); ADP-C-079 added, not yet run. The compiler still refuses every module change until the next changes of BPL-061, and no adapter lists 0.5.0.
