# Decision records (ADR index)

Status: accepted
Owner: eldon

One file per architecture, security, contract or product-shaping decision. Copy [TEMPLATE.md](TEMPLATE.md). Never edit an accepted ADR's decision; supersede it with a new one. Earlier strategy-phase decisions are in [../strategy/decisions.md](../strategy/decisions.md).

| ADR | Title | Status |
|---|---|---|
| [ADR-0001-working-codename.md](ADR-0001-working-codename.md) | Working codename Orrery, not cleared | Accepted; superseded by ADR-0066 (working-name rule) |
| [ADR-0002-seed-engine-frappe-erpnext.md](ADR-0002-seed-engine-frappe-erpnext.md) | Seed engine is Frappe + ERPNext, behind an adapter | Accepted; line 19 (counsel reviews the GPL boundary) to be superseded by ADR-0074 (research plus narrow counsel opinion) once accepted |
| [ADR-0003-five-parts-four-contracts.md](ADR-0003-five-parts-four-contracts.md) | Five parts and four contracts | Accepted |
| [ADR-0004-one-chat-role-based-views.md](ADR-0004-one-chat-role-based-views.md) | One chat, anyone chats, role-based views | Accepted |
| [ADR-0005-human-review-gate-free-first.md](ADR-0005-human-review-gate-free-first.md) | Human review gate for first clients; free-first with entitlements built in | Accepted |
| [ADR-0006-tenancy-site-per-tenant.md](ADR-0006-tenancy-site-per-tenant.md) | Tenancy is an isolated site per customer on shared in-country infrastructure | Accepted |
| [ADR-0007-identity.md](ADR-0007-identity.md) | Identity model | Accepted |
| [ADR-0008-no-client-specific-code.md](ADR-0008-no-client-specific-code.md) | No client-specific code; component factory; autonomy metrics | Accepted |
| [ADR-0009-repo-workflow.md](ADR-0009-repo-workflow.md) | Repo workflow | Accepted |
| [ADR-0010-model-strategy.md](ADR-0010-model-strategy.md) | Model strategy | Accepted |
| [ADR-0011-interim-design-system.md](ADR-0011-interim-design-system.md) | Interim design system is brand guidelines v1 (Quadrant); logo is a placeholder | Accepted; partly superseded by ADR-0066 (logo, heading typeface) |
| [ADR-0012-phase-2-strategy-decisions.md](ADR-0012-phase-2-strategy-decisions.md) | Phase 2 strategy decisions D-P2-1..11 | Accepted |
| [ADR-0013-change-engine-module.md](ADR-0013-change-engine-module.md) | The prototype change engine becomes a module of Part 2 | Accepted |
| [ADR-0014-theming-and-tenant-branding.md](ADR-0014-theming-and-tenant-branding.md) | Theming and tenant branding | Accepted |
| [ADR-0015-country-packs-calendars-locale.md](ADR-0015-country-packs-calendars-locale.md) | Country packs, calendars and locale | Accepted |
| [ADR-0016-engine-invisibility.md](ADR-0016-engine-invisibility.md) | The engine is invisible to customers | Accepted |
| [ADR-0017-operating-rules-two-founders-and-agents.md](ADR-0017-operating-rules-two-founders-and-agents.md) | Operating rules for two founders and their agents | Accepted |
| [ADR-0018-development-environments-and-progress-viewing.md](ADR-0018-development-environments-and-progress-viewing.md) | Development environments and progress viewing | Accepted |
| [ADR-0019-enforcement-layers.md](ADR-0019-enforcement-layers.md) | Enforcement layers for the operating rules | Accepted |
| [ADR-0020-lane-guard.md](ADR-0020-lane-guard.md) | Lane guard | Accepted |
| [ADR-0021-public-repo-and-branch-protection.md](ADR-0021-public-repo-and-branch-protection.md) | Public repository with branch protection | Accepted |
| [ADR-0022-web-stack.md](ADR-0022-web-stack.md) | Web stack for the marketing site and the app | Accepted |
| [ADR-0023-one-github-account-per-founder.md](ADR-0023-one-github-account-per-founder.md) | One personal GitHub account per founder | Accepted |
| [ADR-0024-four-phase-1-markets.md](ADR-0024-four-phase-1-markets.md) | Four phase-1 markets, no fixed launch order | Accepted |
| [ADR-0025-independent-founder-lanes-in-the-plan.md](ADR-0025-independent-founder-lanes-in-the-plan.md) | Independent founder lanes in the plan | Accepted |
| [ADR-0026-phased-delivery-and-market-pack-track.md](ADR-0026-phased-delivery-and-market-pack-track.md) | Phased delivery, phase exits and the market-pack track | Accepted |
| [ADR-0027-human-floor-action-policy-and-agent-authority.md](ADR-0027-human-floor-action-policy-and-agent-authority.md) | Human floor, action-policy table and agent authority | Accepted |
| [ADR-0028-recoverable-journaled-change-apply.md](ADR-0028-recoverable-journaled-change-apply.md) | Recoverable, journaled change apply (not universal rollback) | Accepted |
| [ADR-0029-engine-disclosure-wording-and-saas-only.md](ADR-0029-engine-disclosure-wording-and-saas-only.md) | Engine disclosure wording and SaaS-only delivery | Proposed |
| [ADR-0030-blueprint-to-engine-mapping-contract.md](ADR-0030-blueprint-to-engine-mapping-contract.md) | Blueprint-to-engine mapping contract | Proposed |
| [ADR-0031-rigid-zone-code-authorship.md](ADR-0031-rigid-zone-code-authorship.md) | Who may write rigid-zone code, and what it must pass | Accepted |
| [ADR-0032-approval-is-a-recorded-review.md](ADR-0032-approval-is-a-recorded-review.md) | Approval is a recorded GitHub review | Accepted; item 1 partly superseded by ADR-0102 once accepted (required approvals 0, code-owner review only on Tier 2 and Tier 3 paths) |
| [ADR-0033-v1-valuation-rounding-and-arabic-review.md](ADR-0033-v1-valuation-rounding-and-arabic-review.md) | v1 stock valuation, rounding and Arabic review defaults | Accepted |
| [ADR-0034-reviewed-level-needs-a-named-reviewer.md](ADR-0034-reviewed-level-needs-a-named-reviewer.md) | A reviewed component names its reviewer | Accepted |
| [ADR-0035-risk-tiered-review.md](ADR-0035-risk-tiered-review.md) | Risk-tiered review and fewer rounds | Accepted; Decisions 1 to 4 to be amended by ADR-0102 once accepted |
| [ADR-0036-tool-api-domain-errors.md](ADR-0036-tool-api-domain-errors.md) | Tool API domain error codes and catalog | Accepted |
| [ADR-0037-manifest-risk-class-and-transition-kind.md](ADR-0037-manifest-risk-class-and-transition-kind.md) | Manifest-declared entity risk class and explicit transition kind | Accepted |
| [ADR-0038-secrets-management.md](ADR-0038-secrets-management.md) | Secrets management: one store interface, signing keys stay in the KMS, nothing secret reaches a log, the repo or a model | Accepted |
| [ADR-0039-role-and-permission-mapping.md](ADR-0039-role-and-permission-mapping.md) | Blueprint roles map to adapter-owned engine roles, field levels and record scopes by a fixed table; anything unmapped or unresolved is denied | Proposed |
| [ADR-0040-tenant-provisioning-service.md](ADR-0040-tenant-provisioning-service.md) | Tenant provisioning is a durable, resumable step machine that observes before it acts and never duplicates a site or a secret | Proposed |
| [ADR-0041-durable-adapter-state-on-tenant-database.md](ADR-0041-durable-adapter-state-on-tenant-database.md) | Durable adapter state lives in the tenant database | Proposed |
| [ADR-0042-zatca-phase-2-vendor-core-rebuild-state.md](ADR-0042-zatca-phase-2-vendor-core-rebuild-state.md) | ZATCA Phase 2: vendor the ERPGulf pure core, rebuild state | Proposed |
| [ADR-0043-department-assistants.md](ADR-0043-department-assistants.md) | Department-scoped assistants in the Blueprint (Blueprint 0.4.0) | Proposed |
| [ADR-0044-ag-ui-agent-to-screen-transport.md](ADR-0044-ag-ui-agent-to-screen-transport.md) | AG-UI as the agent-to-screen transport, not an authority | Proposed |
| [ADR-0045-opening-import-transaction-boundary.md](ADR-0045-opening-import-transaction-boundary.md) | Opening import identity and transaction boundary | Proposed |
| [ADR-0046-opening-import-review-boundaries.md](ADR-0046-opening-import-review-boundaries.md) | Opening import review boundaries | Proposed |
| [ADR-0047-mfa-design.md](ADR-0047-mfa-design.md) | MFA design: TOTP now, step-up, recovery, throttling, session binding | Proposed |
| [ADR-0048-agent-authority-propose-not-act.md](ADR-0048-agent-authority-propose-not-act.md) | Agent authority: agents propose, humans and deterministic code decide | Proposed |
| [ADR-0049-human-review-queue.md](ADR-0049-human-review-queue.md) | Human review queue and the team_reviewed gate evidence | Proposed |
| [ADR-0050-build-state-machine.md](ADR-0050-build-state-machine.md) | Build state machine, draft to live, with the human gates | Proposed |
| [ADR-0051-adapter-role-and-state-namespacing.md](ADR-0051-adapter-role-and-state-namespacing.md) | Adapter-owned engine roles and workflow states carry a reserved prefix, collisions are refused, role.upsert writes the mapped grants | Proposed |
| [ADR-0052-isolated-browser-runner-placement.md](ADR-0052-isolated-browser-runner-placement.md) | Isolated browser runner placement (Tier 5 connector) | Proposed |
| [ADR-0053-model-gateway.md](ADR-0053-model-gateway.md) | Model gateway home, routing, budgets, caching and residency (PLT-009); original author Eldon (#232) | Proposed |
| [ADR-0054-model-call-contract.md](ADR-0054-model-call-contract.md) | Model-call interface contract | Proposed |
| [ADR-0055-purchasing-engine-mapping.md](ADR-0055-purchasing-engine-mapping.md) | Purchasing and price-list engine mapping (contract 0.2.0) | Proposed |
| [ADR-0056-golden-path-mapping-gaps.md](ADR-0056-golden-path-mapping-gaps.md) | Golden-path engine mapping: complete unmapped list, computed fields engine-authoritative | Proposed |
| [ADR-0057-compiler-and-studio-design-confirmations.md](ADR-0057-compiler-and-studio-design-confirmations.md) | Compiler, token-resolver and Studio design confirmations from open questions | Accepted |
| [ADR-0058-design-confirmations-batch-2.md](ADR-0058-design-confirmations-batch-2.md) | Design confirmations batch 2: compiler scope, connector refusals, fonts, Tool API risk | Accepted |
| [ADR-0059-draft-country-packs-in-sandbox.md](ADR-0059-draft-country-packs-in-sandbox.md) | Draft country packs may run in sandbox and test (synthetic data only); partly supersedes ADR-0034 | Accepted |
| [ADR-0064-scheduled-agent-authority-and-budgets.md](ADR-0064-scheduled-agent-authority-and-budgets.md) | Scheduled agents: owner authority, draft-only runs and two-level budgets | Proposed |
| [ADR-0065-ai-drafted-components-enter-factory-as-drafts.md](ADR-0065-ai-drafted-components-enter-factory-as-drafts.md) | AI-drafted component code enters the factory only as an unreviewed sandbox draft | Proposed |
| [ADR-0060-role-assignments-in-regional-store.md](ADR-0060-role-assignments-in-regional-store.md) | Role assignments live in a regional store outside the tenant site, under the security conditions of the GOV-066 review; supersedes ADR-0007 item 9 | Accepted |
| [ADR-0062-tool-api-roles-from-assignment-store.md](ADR-0062-tool-api-roles-from-assignment-store.md) | Tool API section 4 step 2 loads the caller's roles from the regional assignment store, fail closed, re-read on approved execution (Tool API 0.3.3) | Accepted |
| [ADR-0063-country-pack-certification-record.md](ADR-0063-country-pack-certification-record.md) | Country pack certification records: market accountant sign-off, one founder, matching manifest and named reviewer (CMP-035, Q-560); amends ADR-0059 Decision 2's production requirements | Accepted |
| [ADR-0066-final-name-seshna-and-nuqta-s-mark.md](ADR-0066-final-name-seshna-and-nuqta-s-mark.md) | Final product name Seshna (seshna.com) and the Nuqta S mark with Cairo headings; supersedes the ADR-0001 working-name rule and the logo and heading typeface of ADR-0011 (trademark not cleared) | Accepted |
| [ADR-0067-country-pack-production-blockers-and-product-choice.md](ADR-0067-country-pack-production-blockers-and-product-choice.md) | Country pack production rules: per-market product-choice list for PLATFORM-DEFAULT, open blockers refuse production, record checks (CMP-036); amends ADR-0063 and ADR-0059 | Proposed |
| [ADR-0068-ddl-gate-approval-pass-through.md](ADR-0068-ddl-gate-approval-pass-through.md) | A signed, single-use DDL-gate grant lets one audited path add a unique constraint to a new adapter-owned custom field on an allow-listed built-in engine type (BPL-040, Q-603) | Proposed |
| [ADR-0069-gateway-live-binding-audit-spool.md](ADR-0069-gateway-live-binding-audit-spool.md) | Gateway live binding: durable audit spool, identity-bound audit records, request and response size caps (PLT-027) | Proposed |
| [ADR-0070-change-engine-deployment-journal-and-recovery.md](ADR-0070-change-engine-deployment-journal-and-recovery.md) | Change engine deployment journal tables, keyed evidence MAC, legacy-row migration and the locked recovery entry point (CE-SEC-009, CE-SEC-010) | Proposed |
| [ADR-0071-country-pack-store-and-signed-loader.md](ADR-0071-country-pack-store-and-signed-loader.md) | Country pack loader reads signed, published pack versions from the pack store, pinned per tenant, fail closed (CMP-039); interface with CMP-038; proposes the production path that ADR-0059, ADR-0063 and ADR-0067 lead to | Proposed |
| [ADR-0072-derived-reorder-step.md](ADR-0072-derived-reorder-step.md) | Derived reorder step: `sourceOps` empty, `derivedFrom` names the add or remove ops it reconciles; compiled-artifact schema 0.2.0 (BPL-045, Q-627) | Proposed |
| [ADR-0073-change-engine-tenant-identity-from-durable-config.md](ADR-0073-change-engine-tenant-identity-from-durable-config.md) | Change engine tenant identity from a durable site binding, and a dedicated deployment connection (CE-SEC-011 slice 2) | Proposed |
| [ADR-0074-gpl-boundary-research-and-narrow-counsel.md](ADR-0074-gpl-boundary-research-and-narrow-counsel.md) | GPL boundary for SaaS-only delivery answered by research plus a narrow counsel opinion on uncertainties 3 to 6 and the cited statute texts (option C), with its rules enforced; counsel before anything that conveys a copy (LEG-006) | Proposed |
| [ADR-0075-compiler-link-target-order.md](ADR-0075-compiler-link-target-order.md) | Compiler orders phase 4 entity adds by Link target (hard `link` fields, soft relations, no edge into built-in types) and phase 16 quarantines dependants first; a hard Link cycle is split into a later field.add; plan judges steps in order (BPL-051, Q-691, engine adapter 0.2.1) | Accepted |
| [ADR-0076-phase-1-module-scope.md](ADR-0076-phase-1-module-scope.md) | Phase-1 full module suite: Egypt and Qatar first, Saudi Arabia and the UAE one notch behind and excluded from the sold scope until their release criteria pass; signed capability matrix; HRMS as employee master on a GPL dependency; payroll our own service; licence allow-list in CI (GOV-078) | Accepted by Eldon 2026-12-06; partner concurrence pending |
| [ADR-0079-engine-core-modules-in-the-blueprint.md](ADR-0079-engine-core-modules-in-the-blueprint.md) | Engine-core modules join the Blueprint as opt-in `modules` with entity, workflow, role and report vocabularies and a component per module (Blueprint 0.5.0 to 0.8.0; BPL-052 to BPL-055) | Proposed |
| [ADR-0080-ip-boundary-business-logic-outside-the-engine.md](ADR-0080-ip-boundary-business-logic-outside-the-engine.md) | Rigid-zone and country business logic lives in our own services outside the engine process; thin engine apps; no engine imports in services; amends ADR-0076 for payroll and zakat (GOV-079) | Proposed |
| [ADR-0081-email-sending-connector.md](ADR-0081-email-sending-connector.md) | Email sending connector: bring your own provider, staged per-tenant credentials, verified sender domains as go-live items, verified idempotent webhooks feed suppression and DSC-022 consent, RFC 8058 one-click unsubscribe, marketing R3 by a human with approval, tracking off by default (DSC-025) | Proposed |
| [ADR-0083-in-process-app-licence-gpl-3-or-later.md](ADR-0083-in-process-app-licence-gpl-3-or-later.md) | Our in-process engine apps are labelled GPL-3.0-or-later and kept thin; a label only until the IP assignment closes (LEG-021) | Proposed |
| [ADR-0088-model-call-0-4-0-redact-transform.md](ADR-0088-model-call-0-4-0-redact-transform.md) | Model-call 0.4.0 adds the `redact` transform (reviewed per-tool profiles, typed fields, identifier scan), tightens 0.3.0 for `parents` plus `pd_none`; `pd_none` is not anonymised (PLT-041); extends ADR-0054 | Proposed |
| [ADR-0089-business-operations-contract.md](ADR-0089-business-operations-contract.md) | Business-operations contract 0.1.0: narrow transactions separate from the engine adapter, idempotency and natural keys, unknown outcomes reconciled before any retry (DSC-027, Tier 3) | Proposed |
| [ADR-0091-adminclaims-trust-boundary.md](ADR-0091-adminclaims-trust-boundary.md) | AdminClaims trust boundary for tenant-admin memory calls: one tenant-admin claim type minted only by one gateway function from a verified customer-realm token with step-up and a request-time role lookup, stamped per process; one tenant per claim; no caller-supplied roles; humans only; no operator or staff path; reveal off until action-bound step-up; every use and refusal audited (OPR-022, OPR-023) | Proposed |
| [ADR-0096-record-ownership-outbox-and-provider-reconciliation.md](ADR-0096-record-ownership-outbox-and-provider-reconciliation.md) | Record-owner table as the working form of ADR-0076 item 7; ERP-009 engine outbox extended by hooks, one transactional outbox per Seshna store, sequence at append; provider attempts resolved by reading; one scheduled reconciliation job per provider that never posts on its own (GOV-087) | Proposed |
| [ADR-0098-production-eligibility-precondition-for-go-live.md](ADR-0098-production-eligibility-precondition-for-go-live.md) | Go-live requires `blocksProduction` false (single enforcement point); a quote saved under an older rule is refused (OA-012 `requote`) and re-issued, no new data model (BPL-071, Tier 3) | Proposed |
| [ADR-0099-tenant-id-format-exact-site-matching-and-app-level-overrides.md](ADR-0099-tenant-id-format-exact-site-matching-and-app-level-overrides.md) | Strict lowercase tenant id pattern; non-matching ids refused, never normalised; background-job site matching only by the exact `<site>::` prefix (R-032); engine isolation defects fixed by thin app-level hook overrides, upstream untouched; RQ Worker and failed-registry cap next (SEC-021, Tier 3) | Proposed |
| [ADR-0102-faster-review-and-merge-flow.md](ADR-0102-faster-review-and-merge-flow.md) | Faster review and merge flow between the founders (joint proposal of both agent councils): WIP cap, low-risk tier for UI, evals, tests and internal scripts, small PRs, round 1 lists every finding with a two-round cap, cross-vendor pre-review, author merges reviewed Tier 2, auto-merge, automatic row flips, stack depth 1, 24-hour decision defaults with carve-outs, plan freeze inside a gate, G0 exit focus, flow metrics; review enforced by native code-owner review by path plus a `tier-gate` check, with minimal protection on `main` now; Tier 2 and 3 review, security review, lanes, gates and CI unchanged (GOV-093, Tier 3) | Proposed |
