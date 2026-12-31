# ADR-0121: Engine mapping for module concepts

Status: Proposed
Owner: eldon
Approved by: pending. The partner said yes to the content on 2026-12-31, "A for all cards as recommended" ([8258661285](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8258661285)), which their side lists with three conditions: the adapter work stands in a live row (BPL-056), the outdated line of point 1 is corrected, and the cost price exception goes before manufacturing (Consequences). The security read by a second model (RULES 42) is still owed: the partner's side says that its reader of 2026-12-31 does not count, because an Opus model wrote parts of the text ([8258947446](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8258947446)). Eldon has not said yes to the record as a whole.

## Context
ADR-0079 lets a Blueprint switch on engine-core modules and bind entities to concepts. The engine mapping (ADR-0030) could only say "one entity, one engine record type", so it could not express CRM `activity` (four record types), timesheet rows, module switches, or the marketing records the engine must never hold (#395, #396, #397 and #398 reviews; BPL-062).

## Decision
Engine-mapping contract 0.3.0, additive: every 0.2.0 mapping stays valid. The contract has moved on to 0.5.0 since (0.4.0: rule 10, see Consequences; 0.5.0: [ADR-0187](ADR-0187-module-steps-compiled-artifact-0-5-0.md), Proposed). Detail in [engine-mapping.md](../../contracts/engine-mapping.md), "Module concepts".

1. A mapping entry lists the `concepts` its entity is bound to. The compiled artifact carries the same ids since 0.5.0 (ADR-0187, Proposed), and the adapter must pick the engine record from them, never from the entity id or a label. An unknown or mismatched concept is refused: the compiler checks it on every compile (CMP-MAP-010). The engine adapter has no concept code yet and owes its own check before it lists artifact 0.5.0 (BPL-056).
2. An entry has one engine record, several chosen by activity type (`engineRecords`), or none (`platformRecord`, the messaging and email campaigns). Rows of a record are named with `engineRows`.
3. Module switches are mapped apart from fields (`moduleSettings`). The company task status is kept in an adapter-owned field. Every manufacturing setting is written by the certified component.
4. No Blueprint field maps onto a rigid engine field of a module concept's engine record or its rows, keyed on the record rather than on the `concepts` marker, and a target record or row the rigid list does not know is refused. Rigid fields are reached only through a setting the certified component writes; a setting the adapter writes reaches no rigid or unknown target. The item's cost price and selling price in the golden-path mapping are the one dated exception, pinned by a test (rules 8 and 9; `GOLDEN_EXCEPTION` in `services/blueprint/compiler/rigid.py`).
5. A marketing segment never becomes an engine audience, and the engine scheduler never sends. The platform's consent records are the authority; the engine's unsubscribe flags may only restrict. A revoke sets the flag, and only the contact's own later opt-in clears it (Eldon 2026-12-10; confirmed by the partner 2026-12-10, [#691 comment 7584106316](https://github.com/EldonsLogic/Orrery/pull/691#issuecomment-7584106316)). The checks are built in three rows: BPL-047 (compiler), BPL-056 (adapter and engine permissions) and BPL-059 (guard at send). Built so far: the compiler refuses a consent flag on any record but Lead and Contact (CMP-MAP-011).

## Alternatives rejected
- One entity per engine record (separate `call`, `todo`, `note` entities): leaks engine structure into the company's Blueprint and breaks "one concept, one entity" (ADR-0079).
- A separate module-mapping file and schema: two places to say which record an entity is, and the completeness rules would not apply to it.
- Letting a field mapping target a rigid field when flagged: a flag in a mapping document is not a control over posting or valuation.
- Syncing segments into the engine's email groups: gives the engine scheduler a recipient list that no approval froze.

## Consequences
- BPL-061 adds the concept property to the compiled artifact and compiles `modules` blocks.
- BPL-062: the compiler (`services/blueprint/compiler/rigid.py`, called from `compiler/mapping.py`) refuses rigid and unknown targets (rules 8 and 9, CMP-MAP-009 and CMP-MAP-011) and unmatched concepts (CMP-MAP-010) on every compile.
- BPL-062, contract 0.4.0 rule 10 and rigid list 0.3.0 (Eldon 2026-12-16, #747 review L5 option A and line-by-line items 3, 5 and 14): no mapping names a record of the three lists in [engine-rigid-fields.json](../../contracts/engine-rigid-fields.json), which holds the names: `ledgerRecords` (the engine's ledger rows and balances), `ledgerRepostRecords` (records that rewrite or delete ledger history) or `engineConfigRecords` (the engine's configuration, code and access records, from the #747 Fable check), from any entry, setting or operation, whatever its `ledgerEffect`. An `engineMethod` is one of four whole-string forms naming only engine records the mapping maps, in Title Case words; anything else is refused. Each refusal carries a fix hint chosen by the problem. Still open: a record none of these lists names stays allowed on an entry outside rule 8's scope, and `ledgerEffect` is the mapping's own claim (docs/open-questions.md).
- #691 review M5, decided (Eldon 2026-12-10; confirmed by the partner 2026-12-10, #691 comment 7584106316): an unsubscribe written to the engine flag is cleared only by the contact's own later opt-in (a grant captured by the contact, connector-messaging.md section 6), never by a staff or tenant-recorded change.
- The golden-path mapping puts the item cost price on the rigid Item `valuation_rate`. It binds no module today. All of this comes before any item is bound to `manufacturing.item`, in this order ([8258947446](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8258947446)): (1) the adapter has its own rule that keeps the engine's cost price and selling price hidden from every role that may not see them (the partner's side, with a security review); (2) `cost_price` and `selling_price` move to `unmapped` in the golden-path mapping, the studio's practice mapping and the interview mapping of the evals (BPL-047); (3) `GOLDEN_EXCEPTION` is deleted (BPL-047). Step 1 comes first because the table the adapter hides these fields by today (`CONTRACT_NATIVE_FIELDS` in its `mapping.py`) is pinned by a test to the mapping files, where both still stand.
- BPL-056 to BPL-059 verify the engine names on a bench and fill in the native-field rows this mapping leaves unmapped.

## Supersedes
none
