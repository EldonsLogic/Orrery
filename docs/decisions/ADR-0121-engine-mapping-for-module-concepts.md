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
5. A marketing segment never becomes an engine audience, and the engine scheduler never sends. The platform's consent records are the authority; the engine's unsubscribe flags may only restrict, and only a revoke is written to them.

## Alternatives rejected
- One entity per engine record (separate `call`, `todo`, `note` entities): leaks engine structure into the company's Blueprint and breaks "one concept, one entity" (ADR-0079).
- A separate module-mapping file and schema: two places to say which record an entity is, and the completeness rules would not apply to it.
- Letting a field mapping target a rigid field when flagged: a flag in a mapping document is not a control over posting or valuation.
- Syncing segments into the engine's email groups: gives the engine scheduler a recipient list that no approval froze.

## Consequences
- BPL-061 adds the concept property to the compiled artifact and compiles `modules` blocks.
- Still owed under BPL-062: `services/blueprint/compiler/mapping.py` must refuse rigid and unknown targets (rules 8 and 9) and unmatched concepts; today only tests over the examples check them.
- Open for the founders (#691 review M5): a revoke written to the engine's unsubscribe flag is never cleared, so a contact who opts back in stays blocked; this fails safe but must be reconciled with the messaging connector contract.
- The golden-path mapping puts the item cost price on the rigid Item `valuation_rate`. It binds no module today; it must change before that entity is bound to `manufacturing.item`.
- BPL-056 to BPL-059 verify the engine names on a bench and fill in the native-field rows this mapping leaves unmapped.

## Supersedes
none
