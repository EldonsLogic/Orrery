# ADR-0199: An engine mapping names only the records that a list allows

Status: Proposed
Owner: eldon
Approved by: pending. Eldon decided the direction by button on 2027-01-01 ([comment on PR #950](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8280953863)); the partner chose the same direction on 2027-01-01 ([comment](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8281570045)), with a read and a formal approval to follow. No founder has read this record or the contract text yet. The partner's yes is needed, because the mapping contract is used by both sides. Tier 3 (contract, security): a review by a model other than the author's, and the RULES 42 security review.

Plan ID: BPL-047.

## Context
An engine mapping says which engine record a Blueprint entity becomes. Until now rule 10 of [engine-mapping.md](../../contracts/engine-mapping.md) listed what a mapping may not name, and everything else was open. The engine has 925 record types at the pinned commits. The shipped mappings and the module concepts need 42 of them. A list of what is refused has to be complete to be right; a list of what is allowed is right when each name on it is.

## Decision
1. **A mapping names only what is on a list.** [engine-allowed-names.json](../../contracts/engine-allowed-names.json) 0.1.0 holds the record types and row types a mapping may name. Every other name is refused (CMP-MAP-014), in sandbox and in production, whatever the status of the mapping. The spelling is exact.
2. **In every place where a name can stand**, also where it stands indirectly: through a table field, which decides the row type, and as the value of a field that names a record type. Rule 10 of the mapping contract lists the places.
3. **One use for each name:** a record that is written, a row, a settings record that only a module setting reaches, or a record that is only linked to.
4. **Two checks.** The refused lists, the rigid fields and the switch fields of engine-rigid-fields.json stay. The two checks overlap, and each refuses some things that the other does not look at, so every compile runs both. A name on both stops the compile.
5. **What is on the list** is what the shipped mappings and the module concepts need, and nothing for later. Each entry says why it is there, what needs it, what the engine does when the record is saved and submitted, and whether that code was read in full or by the lines that write.
6. **How a name is added.** One pull request that changes the list, and nothing else of it. Either founder, or an agent in a plan row of theirs, may propose it. It gives the reason and the mapping or concept that needs the name, and reads what a save and a submit do. It is a contract change: Tier 3, a security review by a different model, and the yes of both founders. Nobody adds a name inside a change that is about something else, and a mapping that needs a new name waits for it.
7. **Fields.** The list closes names, and no field of a record that it allows. Single fields are closed by `switchFields` of engine-rigid-fields.json, for every writer: 526 fields on 36 records. They open a payment, the use of an advance, a write-off, a return or credit note, a stock posting by an invoice, a transfer between warehouses or a stock reservation; lift or set a check, a limit or a block; carry a cost, a stock value, a posting, a commission, an exchange rate or a progress that the engine keeps; switch on sending, a sync, a public page, access, a job or a valuation rule; or link to a record that decides an account or an access and that no mapping may name. How the list is made: the first 52 came from reading field names and posting code, which a later read found incomplete. Since then `scripts/check_engine_field_list.py` takes the 1254 switch-like fields on 39 records that a mapping can write (each check, choice, number, date and code field, and each link that decides an account or an access) from the engine's record types and fails on a field that is neither closed, nor rigid or reserved, nor open with a reason; 590 are open. Which answer a field gets is a judgement; in doubt it is closed, unless a shipped mapping uses it. **No founder has approved the closing of single fields yet (Q-1048):** the yes of both was to a list of allowed records. A field is opened again the way a name is added (point 6).
8. **When the engine pin moves**, every entry is read again before `readAt` changes. `scripts/check_engine_rigid_list.py` compares the list with the source (use, table fields, fields that name a record), and a test is red until `readAt` fits the pins.

## Alternatives rejected
- **Single fields by reading only.** Each new read found more of them, and nothing said when the list was complete.
- **Only the list of refused records.** It has to find every record that matters in 925, again at every pin; a name it misses is open.
- **The allowed list alone.** An allowed record still posts and writes other records, and some of its fields stay closed, so the rigid fields and the search stay useful. Running both costs little.
- **A field for record types in the component manifest.** Each component would then say for itself what it may name. The list is a decision of the platform.
- **Adding HR, payment and stock records now.** No mapping needs them, and a name nobody uses is not reviewed against a real use.

## Consequences
- Selling, buying, item prices, CRM, projects and manufacturing work as before; the artifacts of every shipped mapping are the same, byte for byte.
- The records of HR and payroll, payments, stock moves, pricing rules, tax rules, quotes and every other area cannot be named, and each area waits for one reviewed change before it can be built.
- The fields of point 7 are closed on the allowed records. Every other field of an allowed record that is not rigid can still be mapped, those for discounts and payment terms among them. What a customer may need later and cannot be mapped now (an owner of a lead, a product group, a tax template, batch and serial tracking, a blocked customer) waits for a reviewed change.
- A link field could point at any record until now; it points at a listed one now.
- A module setting reaches a listed record only, also when the component that writes it is certified for ledger or tax.
- The binding of Email Campaign cannot be mapped until a reviewed change opens it.
- The mapping contract is 0.6.0. ADR-0121 stays as it is; this decision adds to its rule 10.

## Open
- What the entries say comes from the source of the engine, not from a running one (UNVERIFIED).
- The search of point 7 finds fields by what the engine's record type declares. Free text, pictures, table fields and links to records that decide no account or access are outside it, and the reason of an open field was given by name and type, with the code read for the doubtful ones only, so a wrong answer is possible; a missing one is not.
- `disabled` of a supplier is open, because the shipped purchasing mapping writes it, while the same field of a customer and of an item is closed. The founders decide whether the three should be alike (Q-1048).
- Whether the approval of a submit also covers a second posting that the engine makes in the same submit is Q-1048.
- 24 of the 42 entries were read by the lines that write, not in full; the entry says so.
- The compiler knows a field's type only from what the mapping says. A field that is a link in the engine and is declared as text is not seen as a link.
- `namesRecords` holds the fields that the engine itself declares as the type of a link (a link to its record types, or the type field of a dynamic link). A field that holds such a name as plain text only would not be found.
