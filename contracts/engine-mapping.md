# Blueprint-to-engine mapping contract

Status: draft
Owner: eldon
Version: 0.4.0

The contract that says how a Blueprint becomes documents, fields, roles and actions in the pinned engine. It is the interface between the Blueprint side (this lane) and the real-engine proof (ERP-021, ERP-022). Schema: [engine-mapping.schema.json](engine-mapping.schema.json). Examples: [examples/engine-mapping-golden-path.json](examples/engine-mapping-golden-path.json) (the sale) and [examples/engine-mapping-purchasing.json](examples/engine-mapping-purchasing.json) (supplier, price list, purchase order, receipt and supplier invoice; BPL-034, added in 0.2.0). The sale and purchasing examples are separate mappings over the same fixture Blueprint; an entity is mapped in only one of them. [examples/engine-mapping-modules.json](examples/engine-mapping-modules.json) (0.3.0, BPL-062) maps the module concepts over [examples/blueprint-modules-minimal.json](examples/blueprint-modules-minimal.json). Decisions: ADR-0030, ADR-0055 and [ADR-0121](../docs/decisions/ADR-0121-engine-mapping-for-module-concepts.md) (all Proposed). Scenario it serves: [../docs/specs/golden-path-trading-sale.md](../docs/specs/golden-path-trading-sale.md).

## What a mapping contains
- **Entities and fields:** each Blueprint entity maps to one engine document type (module entities may map to several, or to none: see Module concepts) with a kind (master, document, child), whether it is submittable, and what posting it causes (`none`, `stock`, `gl`, `stock_and_gl`). Each field maps to an engine field and type; a link names the engine document it links to; a value that lives on another engine document (for example a selling price on a price row) uses `via`.
- **Computed fields:** the engine is the authority. A computed field states its inputs, the aggregation over child lines, the rounding and what triggers recalculation, so a total can be traced to its lines. The platform never recomputes it; the expressions only document the contract and check golden numbers in tests.
- **Roles:** each Blueprint role maps to a role the adapter creates and owns (never a built-in engine role). A grant lists actions per entity and may mask fields (for example item cost hidden from sales). Grants may not exceed what the Blueprint role allows.
- **Operations:** each action the golden path needs (create, submit, make a delivery from an order, make an invoice from a delivery, post) names the engine's supported document operation, the idempotency key parts, preconditions, and whether the human floor applies (ADR-0027). No operation writes ledger entries directly.

## Rules
1. A mapping starts as `draft` and becomes `verified` only after a recorded bench run on the pinned engine passes the real-adapter checks (ERP-021, ERP-022). Until then every engine-side name is UNVERIFIED.
2. Every mapped entity, field, type and role must exist in the Blueprint file named in `blueprintRef`; `services/blueprint/tests/test_engine_mapping.py` checks this in CI.
3. A submit that causes a ledger effect carries `humanFloor: true`.
4. The mapping never names the engine product; engine names are document and field names only.
5. Changes to a verified mapping need a new version and a bench run. Version numbers follow [README.md](README.md) rule 1.
6. Completeness: every Blueprint field of a mapped entity is either mapped or listed under `unmapped` with a non-empty reason, never both.
7. Computed authority: a field the Blueprint marks as computed is never mapped as a plain field; it carries `computed.authority: "engine"`, so the engine stays the authority for the value (for example the sales invoice outstanding amount).
Rules 6 and 7 apply to every mapping example and `services/blueprint/tests/test_engine_mapping.py` checks both over every `contracts/examples/engine-mapping-*.json` in CI.
8. Rigid fields (0.3.0): the rule is keyed on the engine record, not on the `concepts` marker. It covers every entry with `concepts`, every entry whose engine record is the record of a module concept in [engine-rigid-fields.json](engine-rigid-fields.json) (with or without `concepts`), and their child entries. On such an entry no Blueprint field maps onto a rigid engine field of the record or of its rows, whether through `engineField`, `engineRow`, a child entry (a row of the parent's record), `via` (to a record or to a row type, looked up through its parent records), `fieldTargets` or `fixedValues`. A target record or row type the list does not know is refused (fail closed). An entry with `concepts` maps exactly the engine records the list names for each of its concepts. A rigid field is reached only through a module setting written by the certified component (rule 9). From any entry, in or out of that scope (0.3.1): a rigid field of a record or row type the list knows is refused; a row type counts as rigid in every record that lists it, whatever parent is named, and under a known record every row type of that record counts, whatever the row label says (the engine picks the row type from the table field); a row label is known only where the list names it under that record (CRM Note is the `notes` row of Lead and Opportunity); child-table fields (`parent.engineField`, `engineRows[].engineField`, `asRowsOf.engineField`) are targets on the record that holds the table; an engine field name a target uses is plain snake case (`^[a-z][a-z0-9_]*$`); a record or row name a target or setting uses that matches a listed one only after ignoring case, spaces or hidden characters is refused; a `parent` names an entity that has a mapping entry, and a `child` entry has a `parent`. The compiler refuses all of this for every compile (`services/blueprint/compiler/rigid.py`, CMP-MAP-009). `services/blueprint/tests/test_engine_mapping_modules.py` checks the in-scope rigid and unknown targets of every example. One dated exception, pinned by that test and honoured by the compiler only for a draft mapping in `sandbox`: the golden-path sale mapping puts the item's `cost_price` on Item `valuation_rate` (rigid) and its selling price on Item Price (not in the list). It must be resolved before that item entity is bound to `manufacturing.item`.
9. Module settings (0.3.0): a setting the adapter writes (`setBy: "adapter"`) never reaches a rigid field of a record or row, never a record or row type the rigid list does not know, and an adapter-owned field is never a rigid one. Every `moduleSettings` name is a setting path of the Blueprint schema's module block. The schema enforces only the `manufacturing.*` writer; the compiler refuses the rest, a malformed engine field or record name in any setting, and an `engineFlags` target other than those listed under Marketing (CMP-MAP-011), and `services/blueprint/tests/test_engine_mapping_modules.py` checks the setting rules over every example.
10. Ledger records (0.4.0): no mapping writes to a ledger record of [engine-rigid-fields.json](engine-rigid-fields.json) `ledgerRecords` (GL Entry, Stock Ledger Entry, Payment Ledger Entry; the engine alone writes them from a submitted document). From any entry, with or without `concepts`, whatever its `ledgerEffect` and with no exception, the compiler refuses an entry, engine record, `engineRows`, `asRowsOf` or field `engineRow` that names one, and any target on one through `engineField`, `engineRow`, `via`, a child entry or a child of such an entry (CMP-MAP-009), and a module setting that reaches one, whoever writes it (CMP-MAP-011). The names are compared ignoring case, spaces, underscores and hidden characters; a record or row name an entry gives with non-ASCII or irregular characters is refused outright. No target, `via` key or setting field may be the engine's reserved document key `doctype`, `parenttype` or `parentfield`. A link field (`engineLinkDoctype`) may still point at a ledger record: it writes the linking record, not the ledger row. Decision: Eldon 2026-12-16 (#747 review L5, option A).
Rule 3 applies to module entries too: every submit and cancel of a submittable entry with a ledger effect carries `humanFloor: true`, and `services/blueprint/tests/test_engine_mapping.py` checks it over every example.

## Purchasing and price lists (0.2.0, draft)
- Supplier, price list and purchase order post nothing. The purchase receipt posts stock and, under the perpetual inventory the golden path sets, the received-not-billed ledger entry (`stock_and_gl`); the supplier invoice posts to the ledger only (`gl`), made from the receipt with stock update off. Both submits carry `humanFloor: true`.
- A Blueprint price-list line maps to the engine's separate item price document, not a child table, so it is mapped as a master keyed by price list and item.
- Price-list validity, customer group, the default flag, quantity breaks, supplier payment terms and bank details, paid amount and the invoice scan are listed under `unmapped` with reasons.
- Purchase lines map `unit_cost` to the engine's `price_list_rate`, so the engine applies `discount_percentage` to derive its own `rate` and `amount`; `line_total` stays the engine-computed `amount`. The bench (ERP-021, ERP-022) must check discount handling for both the golden-path and the purchasing examples.
- The supplier invoice date maps to the engine `bill_date`; the receipt date maps to `posting_date` with the adapter setting `set_posting_time`. Due date, outstanding amount and payment terms are listed under `unmapped` ("mapped with payments").
- The adapter sets the price list currency, a rejected warehouse for receipts with rejected quantity, and a read-only field mask carries the Blueprint `readOnlyFields` (warehouse keeper on the purchase order). Confirming an order does not send it to the supplier; sending is a separate action.
- Every engine-side name is UNVERIFIED until a bench run; the adapter's own entity table must follow this contract before a role grant on these entities is allowed.

## Module concepts (0.3.0, draft)
Module vocabulary: [blueprint-modules.md](blueprint-modules.md) (ADR-0079). Every engine-side name here is UNVERIFIED until a bench run; the new ones were read from the pinned source (erpnext v15.124.5, https://github.com/frappe/erpnext/tree/v15.124.5, and frappe v15.126.0, https://github.com/frappe/frappe/tree/v15.126.0, accessed 2026-12-10).

### How a concept reaches the adapter
1. A Blueprint binds a concept to an entity (`modules.<module>.entities.<concept>`). The mapping entry for that entity lists those concepts in `concepts` (`crm.opportunity`; a shared entity lists several, such as `crm.campaign` and `marketing.campaign`).
2. The compiled artifact carries the same concept ids with the entity. They are platform words, never engine names. The artifact property is not in [compiled-artifact.schema.json](compiled-artifact.schema.json) yet: the compiler work (BPL-061) adds it.
3. The adapter picks the engine record from the mapping entry for the concept, never from the entity id or a label. A concept with no entry, or an entry whose concepts differ from the Blueprint's binding, must be refused, with no fallback to a custom record. The compiler refuses both (CMP-MAP-010, BPL-062); the adapter does not check it yet (BPL-061).

### Concept to engine record
An entry takes exactly one of three forms: `engineDocType` (one record), `engineRecords` (several) or `platformRecord: true` (none); the schema refuses an entry with two. The last two need `concepts`, and a platform record has no `engineRows`. A field's `engineRow` is one of its entry's `engineRows`.

| Concept | Engine record (internal) |
|---|---|
| `crm.lead`, `crm.opportunity`, `crm.customer`, `crm.contact` | Lead, Opportunity, Customer, Contact |
| `crm.campaign`, `marketing.campaign` | Campaign (one entity, both concepts) |
| `crm.activity` | by activity type: `note` CRM Note rows of the Lead or Opportunity; `call`, `meeting`, `visit` Event with `event_category` Call, Meeting, Event; `follow_up` ToDo; `email`, `message` Communication |
| `projects.project`, `projects.task` | Project, Task |
| `projects.timesheet` | Timesheet; hours and the other line values on its Timesheet Detail rows (`engineRows`, and `engineRow` on the field) |
| `projects.activity_type` | Activity Type (not bound in the example) |
| `manufacturing.*` | Item, BOM, Work Order, Job Card, Operation, Workstation, Routing, Subcontracting Order, Subcontracting Receipt, one per concept |
| `marketing.messaging_campaign`, `marketing.email_campaign` | none: a platform record kept by the marketing component (`platformRecord`) |

For `engineRecords`, each record names the activity types it holds and, in `fieldTargets`, where each Blueprint field of the entity goes on it (null when it has no place for it). Every activity type is held by exactly one record. Notes exist only on a Lead or an Opportunity: the engine's Customer has no notes table.

### Module settings (`moduleSettings`)
A module setting is not a Blueprint field. Each row names the engine fields it reaches (none when it only switches records or screens on) and who writes them.

| Setting | Engine field (internal) | Written by |
|---|---|---|
| `projects.taskStatuses` | Task `status` (the engine status each company status maps to) and an adapter-owned field `company_task_status` holding the company's own status | adapter |
| `manufacturing.bom.multiLevel` | Work Order `use_multi_level_bom` | certified component |
| `manufacturing.bom.withOperations` | BOM `with_operations` | certified component |
| `manufacturing.materialTransfer` | BOM and Work Order `transfer_material_against` | certified component |
| `manufacturing.operations.enabled`, `.jobCards` | none known (job cards come from work order operations, UNVERIFIED) | certified component |
| `manufacturing.batchFromWorkOrder` | Manufacturing Settings `make_serial_no_batch_from_work_order` | certified component |
| `manufacturing.warehouses.workInProgress`, `.finishedGoods`, `.scrap` | Manufacturing Settings `default_wip_warehouse`, `default_fg_warehouse`, `default_scrap_warehouse` | certified component |
| `manufacturing.subcontracting.enabled` | Item `is_sub_contracted_item`, Purchase Order `is_subcontracted`, per record | certified component |

Every `manufacturing.*` setting is written by the certified component (BPL-058, Tier 3), never by the compiler or a generic adapter write; the schema refuses a mapping that names another writer. The Manufacturing Settings values are one per site, not per company (a single settings record at the pinned tag, UNVERIFIED).

Not mapped yet: `projects.timesheets` (`enabled`, `billable`, `invoicingComponent`). `billable` reaches the rigid billing selectors (Timesheet Detail `is_billable`, `billing_hours`), so when it is mapped it is written by the certified invoicing component, never the adapter (rule 9; BPL-057).

The subcontracting receipt posts stock and ledger entries; its submit and cancel operations carry the human floor and only the certified manufacturing component (BPL-058) asks for them.

### Marketing audience and consent (`marketingAudience`)
- A segment never reaches the engine as an audience: the marketing component computes the members in code, and the frozen list bound to the R3 approval goes to the messaging or email connector. No segment, recipient list or engine email campaign is written, and the engine scheduler never sends.
- Consent records are the platform's (DSC-022). The engine's `unsubscribed` flags on Lead and Contact (the only ones `engineFlags` may list, refused otherwise by the compiler, CMP-MAP-011; Customer has no such field at the pinned tag, so a customer member is checked through its contact) may only restrict: a set flag blocks the send, a clear flag grants nothing. A revoke is written to the engine flag. The flag is cleared only by the contact's own later opt-in: the latest consent record for the key is a grant captured by the contact (`capturedBy: contact`) that supersedes the revoke, as [connector-messaging.md](connector-messaging.md) section 6 requires after a STOP. A grant a tenant user records, or any other staff or tenant-recorded change, never clears it (`platformToEngine: revoke_or_contact_opt_in`, `flagClearedBy: contact_opt_in`). Decision: Eldon 2026-12-10 (#691 review M5); partner to confirm.

## Not covered yet
Payments, returns, tax, quotes, credit notes, stock transfers, connectors and country packs. They get their own mappings as the paths are agreed.
