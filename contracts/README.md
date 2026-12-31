# Contracts

Status: draft
Owner: eldon

The contracts are the source of truth for how the five parts of the platform talk to each other. Code, prompts and docs follow the contracts, not the other way round. Architecture context: [overview](../docs/architecture/overview.md).

| # | Contract | File | Version |
|---|---|---|---|
| 1 | Blueprint schema (modules: [blueprint-modules.md](blueprint-modules.md), ADR-0079 Proposed) | [blueprint.schema.json](blueprint.schema.json) | 0.17.0 |
| - | Blueprint schema versions: every value `meta.schemaVersion` can have and its schema file, older ones in `blueprint-versions/` (ADR-0144 Proposed; negative examples `examples/invalid/blueprint-schema-version-cases.json`, tests `tests/test_blueprint_versions.py`) | [blueprint-versions.json](blueprint-versions.json) | 0.1.0 |
| 2 | Component manifest | [component.manifest.schema.json](component.manifest.schema.json) | 0.3.0 |
| 3 | Tool API | [tool-api.md](tool-api.md) | 0.10.0 |
| - | Tool API domain error catalog | [tool-api-error-catalog.json](tool-api-error-catalog.json), [schema](tool-api-error-catalog.schema.json) | 0.8.0 |
| 4 | Event stream (0.2.0 adds the proposed `payment.*` types, ADR-0077; 0.3.0 adds `message.*`, `consent.*` and `meter.message_sent`, ADR-0078; 0.4.0 adds the chat, memory audit and `component_request.*` types and `amended_from_id`, ADR-0084; 0.5.0 adds `data.report_read`, ADR-0126; 0.6.0 adds `message.withdrawn` and the channel `instagram`, ADR-0149; 0.8.0 adds `agent.spend_window_reset`, ADR-0167; 0.10.0 adds `posting_date` on `document.issued`, ADR-0172; 0.11.0 adds `agent.notice_sent`, ADR-0169; 0.12.0 adds `country_pack.pin_changed`, ADR-0166) | [events.md](events.md) | 0.12.0 |
| - | Connector interface | [connector-interface.md](connector-interface.md) | 0.1.0 |
| - | Messaging and SMS connector (draft, ADR-0078 Proposed; 0.2.0 records a STOP with a missing, malformed or implausible provider time and adds button replies, ADR-0123 Proposed; 0.3.0 opens Instagram and removes the words of a message its sender withdrew from the connector's record, ADR-0149 Proposed; examples `examples/connector-messaging-*.json`, negative examples `examples/invalid/`) | [connector-messaging.md](connector-messaging.md), [schema](connector-messaging.schema.json) | 0.3.0 |
| - | Build states | [build-states.md](build-states.md) | 0.1.0 |
| - | Engine adapter (operations, errors, conformance; schemas in [engine-adapter/](engine-adapter/)) | [engine-adapter.md](engine-adapter.md) | 0.4.2 |
| - | Engine built-in entities (draft, ADR-0075, Q-722; Blueprint entities whose engine type exists before any step) | [engine-builtin-entities.json](engine-builtin-entities.json) | 0.1.0 |
| - | Compiled artifact | [compiled-artifact.schema.json](compiled-artifact.schema.json) | 0.4.0 |
| - | Model-call interface (draft, ADR-0054 and ADR-0088 Proposed; examples `examples/model-call-*.json`) | [model-call.md](model-call.md), [schema](model-call.schema.json) | 0.6.0 |
| - | Engine rigid-zone fields per engine record (internal, UNVERIFIED; validator BP-MOD-001, ADR-0079; 0.3.0 adds `ledgerRecords`, `ledgerRepostRecords` and `engineConfigRecords`, compiler CMP-MAP-009 and CMP-MAP-011) | [engine-rigid-fields.json](engine-rigid-fields.json) | 0.3.0 |
| - | Blueprint-to-engine mapping (draft, ADR-0030, ADR-0055 and ADR-0121 Proposed; 0.3.0 adds module concepts; 0.4.0 adds refused records and `engineMethod` forms, rule 10; schema 0.3.0) | [engine-mapping.md](engine-mapping.md), [schema](engine-mapping.schema.json) | 0.4.0 |
| - | Country pack store: publish record, index and tenant pin (draft, ADR-0071 Proposed, Q-656; examples `examples/country-pack-*.json`, negative examples `examples/invalid/`) | [country-pack-store.md](country-pack-store.md), schemas [record](country-pack-record.schema.json), [index](country-pack-index.schema.json), [pin](country-pack-pin.schema.json), [change record](country-pack-change-record.schema.json), [registry row](country-pack-registry-row.schema.json), [floor](country-pack-floor.schema.json), [common](country-pack-common.schema.json) | 0.5.2 |
| - | Payments connector (draft, ADR-0077 Proposed; 0.2.0 adds the checkout behind a public pay link, ADR-0190 Proposed, schema unchanged at 0.1.0; examples `examples/payments-*.json`, negative examples `examples/invalid/payments-*.json`, tests `tests/test_payments_contract.py`) | [connector-payments.md](connector-payments.md), [schema](connector-payments.schema.json) | 0.2.0 |
| - | Shipping connector (draft, ADR-0090 Proposed; fixtures `../connectors/shipping/fixtures/`, tests `tests/test_shipping_contracts.py`) | [shipping-connector.md](shipping-connector.md), [schema](shipping-connector.schema.json) | 0.2.0 |
| - | Email sending connector (draft, ADR-0081 Proposed; 0.2.0 adds the limits and corrects the webhook section, ADR-0158 Proposed; 0.3.0 says how a sender domain is named and proved and when it fails, and adds `failingSince`, ADR-0163 Proposed; examples `examples/connector-email-*.json`, negative examples `examples/invalid/connector-email-*.json`, tests `tests/test_email_contracts.py`) | [connector-email.md](connector-email.md), [schema](connector-email.schema.json) | 0.3.0 |
| - | Business operations: narrow business transactions, idempotency, unknown outcomes (draft 0.5.0, ADR-0089, ADR-0100, ADR-0105, ADR-0108 and ADR-0114 Proposed; vectors `business-operations-conformance.json`, examples `examples/business-operations-*.json`) | [business-operations.md](business-operations.md), [schema](business-operations.schema.json) | 0.5.0 |
| - | Gap-analysis kinds: report kinds and the statutory (rigid) ones, read by gap analysis, quote, owner approval and the component request pipeline (draft, ADR-0101 Proposed, BPL-075; tests `services/discovery/gap_analysis/tests/test_kinds_one_source.py`) | [gap-analysis-kinds.json](gap-analysis-kinds.json) | 0.1.0 |
| - | Report and department read routes (draft, ADR-0126 Proposed, Q-895; consumers `web/app/src/reports/httpPort.ts` and `web/app/src/departments/httpPort.ts`, producer OPR-046) | [report-routes.md](report-routes.md) | 0.3.1 |
| - | Customer document route: a receipt or statement as a PDF, read as the signed-in user, and the gateway-to-engine hand-back (draft, ADR-0145 Accepted; 0.2.0 settles the key window and the version item's length and names where 7b keeps keys, tenant id and alert counts, ADR-0181 Proposed; producer the gateway handler and engine method of ERP-025 slices 7b, 7c and 7e, route off) | [document-routes.md](document-routes.md) | 0.2.0 |
| - | Document template settings and the check before a tax invoice is printed (draft, ADR-0162 Proposed, WEB-009; consumer `web/app/src/settings/documents/httpPort.ts`, producer and tests `services/operate/doctemplates/`) | [document-templates.md](document-templates.md), [schema](document-templates.schema.json) | 0.1.0 |
| - | Staff routes of country pack publishing (draft, ADR-0150 Proposed; consumer `web/app/src/packpublish/httpPort.ts`, producer `services/control-plane/packpublish/routes.py`, gateway routes not built) | [pack-publish-routes.json](pack-publish-routes.json) | 0.1.0 |
| - | Members, open invites and roles of a company (draft, ADR-0159 Proposed; consumer `web/app/src/settings/users/httpPort.ts`, producer `services/control-plane/members/routes.py`, gateway routes not built) | [member-routes.json](member-routes.json) | 0.1.0 |
| - | Notification and live-update stream (draft, ADR-0097 Proposed; consumer `web/app/src/updates/`, producer OPR-027, tests `services/operate/tests/agui/test_updates_contract.py`; 0.3.0 adds the surface `agents`, ADR-0169) | [updates-stream.md](updates-stream.md) | 0.3.0 |

Examples: [examples/blueprint-trading-minimal.json](examples/blueprint-trading-minimal.json), [examples/blueprint-modules-minimal.json](examples/blueprint-modules-minimal.json) (engine-core modules), [examples/blueprint-current-version-minimal.json](examples/blueprint-current-version-minimal.json) (the smallest Blueprint at the current version), [examples/engine-mapping-golden-path.json](examples/engine-mapping-golden-path.json) and [examples/engine-mapping-purchasing.json](examples/engine-mapping-purchasing.json) (fictional data; must always validate against their schemas; a Blueprint against the version it names).
Compiled-artifact samples: [examples/compiled-artifact-add-field.json](examples/compiled-artifact-add-field.json), [examples/compiled-artifact-add-workflow-state.json](examples/compiled-artifact-add-workflow-state.json), [examples/compiled-artifact-remove-field.json](examples/compiled-artifact-remove-field.json) (fictional; built from the example Blueprint with bpdiff hashes).

## Rules
1. **Versioning.** Every file carries a `version` (JSON files: top-level `version`; Markdown files: the `Version:` line). Semantic versioning: patch = clarification, minor = backward-compatible addition, major = breaking change. While the major is 0, minor bumps may break; say so in the ADR.
2. **Changes need an ADR.** Any change to a contract needs a decision record in [docs/decisions/](../docs/decisions/) that links the diff. Patch-level wording fixes are exempt.
3. **Examples travel with schemas.** A schema change that breaks the example must fix the example in the same PR. CI validates every example against its schema (JSON Schema draft 2020-12).
4. **Tooling note.** The schemas use a top-level `version` and an `x-validator-rules` annotation. Strict validators (for example Ajv strict mode) must register them as known keywords or run with `strict: false`.
5. **Names.** The `$id` values are `urn:platform:contract:*`, so renaming the product never touches a contract.
6. **No customer data** in any example. Fictional names only.
7. **Consumers pin.** Services declare the contract versions they support; the control plane refuses to route a Blueprint to a compiler that does not support its `schemaVersion`.

## What is not a contract
Internal service APIs, database tables and prompts are implementation. If two parts depend on it, promote it to a contract here.
