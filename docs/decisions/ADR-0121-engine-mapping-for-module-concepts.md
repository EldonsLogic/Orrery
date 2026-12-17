# ADR-0121: Engine mapping for module concepts

Status: Proposed
Owner: eldon
Approved by: pending

## Context
ADR-0079 lets a Blueprint switch on engine-core modules and bind entities to concepts. The engine mapping (ADR-0030) could only say "one entity, one engine record type", so it could not express CRM `activity` (four record types), timesheet rows, module switches, or the marketing records the engine must never hold (#395, #396, #397 and #398 reviews; BPL-062).

## Decision
Engine-mapping contract 0.3.0, additive: every 0.2.0 mapping stays valid. Detail in [engine-mapping.md](../../contracts/engine-mapping.md), "Module concepts".

1. A mapping entry lists the `concepts` its entity is bound to. The compiled artifact will carry the same ids and the adapter picks the engine record from them, never from the entity id or a label. An unknown or mismatched concept must be refused (not checked in code yet).
2. An entry has one engine record, several chosen by activity type (`engineRecords`), or none (`platformRecord`, the messaging and email campaigns). Rows of a record are named with `engineRows`.
3. Module switches are mapped apart from fields (`moduleSettings`). The company task status is kept in an adapter-owned field. Every manufacturing setting is written by the certified component.
4. No Blueprint field maps onto a rigid engine field of a module concept's engine record or its rows, keyed on the record rather than on the `concepts` marker, and a target record or row the rigid list does not know is refused. Rigid fields are reached only through a setting the certified component writes; a setting the adapter writes reaches no rigid or unknown target. The golden-path item cost price is the one dated exception, pinned by a test (rules 8 and 9).
5. A marketing segment never becomes an engine audience, and the engine scheduler never sends. The platform's consent records are the authority; the engine's unsubscribe flags may only restrict. A revoke sets the flag, and only the contact's own later opt-in clears it (Eldon 2026-12-10; partner to confirm).

## Alternatives rejected
- One entity per engine record (separate `call`, `todo`, `note` entities): leaks engine structure into the company's Blueprint and breaks "one concept, one entity" (ADR-0079).
- A separate module-mapping file and schema: two places to say which record an entity is, and the completeness rules would not apply to it.
- Letting a field mapping target a rigid field when flagged: a flag in a mapping document is not a control over posting or valuation.
- Syncing segments into the engine's email groups: gives the engine scheduler a recipient list that no approval froze.

## Consequences
- BPL-061 adds the concept property to the compiled artifact and compiles `modules` blocks.
- BPL-062: the compiler (`services/blueprint/compiler/rigid.py`, called from `compiler/mapping.py`) refuses rigid and unknown targets (rules 8 and 9, CMP-MAP-009 and CMP-MAP-011) and unmatched concepts (CMP-MAP-010) on every compile.
- BPL-062, contract 0.4.0 rule 10 and rigid list 0.3.0 (Eldon 2026-12-16, #747 review L5 option A and line-by-line items 3, 5 and 14): no mapping names a record of `ledgerRecords` (the engine's ledger rows and balances: GL Entry, Stock Ledger Entry, Payment Ledger Entry, Advance Payment Ledger Entry, Bin, Account Closing Balance), `ledgerRepostRecords` (records that rewrite or delete ledger history) or `engineConfigRecords` (the engine's configuration, code and access records, from the #747 Fable check), from any entry, setting or operation, whatever its `ledgerEffect`. An `engineMethod` is one of four whole-string forms naming only engine records the mapping maps, in Title Case words; anything else is refused. Each refusal carries a fix hint chosen by the problem. Still open: a record none of these lists names stays allowed on an entry outside rule 8's scope, and `ledgerEffect` is the mapping's own claim (docs/open-questions.md).
- #691 review M5, decided (Eldon 2026-12-10; partner to confirm): an unsubscribe written to the engine flag is cleared only by the contact's own later opt-in (a grant captured by the contact, connector-messaging.md section 6), never by a staff or tenant-recorded change.
- The golden-path mapping puts the item cost price on the rigid Item `valuation_rate`. It binds no module today; it must change before that entity is bound to `manufacturing.item`.
- BPL-056 to BPL-059 verify the engine names on a bench and fill in the native-field rows this mapping leaves unmapped.

## Supersedes
none
