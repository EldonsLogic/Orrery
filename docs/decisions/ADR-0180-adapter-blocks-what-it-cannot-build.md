# ADR-0180: The engine adapter blocks what it cannot build, and lists on built-in records only as the mapping names them

Status: Proposed
Owner: eldon
Approved by: pending, nobody yet. It writes down Q-968 in docs/open-questions.md, answered on both sides: Eldon's side 2026-12-24 on his general word ("accept what needs accepting"; not gone through point by point, he can still change it), the partner 2026-12-27. Tier 3 (`/contracts`): Eldon's line-by-line read and a security review by a different model (RULES 42) are pending.

## Context
The real engine adapter answered "applied" for steps it built only in part. BPL-033 turned most of them into refusals
(`unsupported_value_type`), but the contract did not say so, and one case stayed open: an `entity.add` of an entity
mapped to a built-in engine record that carries an inline relation. The adapter answered "applied" and wrote nothing,
even for a list the engine does not have. The contract's own example Blueprint had such a case: its sales order list
pointed to `item`, while the golden-path mapping names `sales_order.lines` to `sales_order_line`. Q-968 asked
(1) whether the contract says what the adapter blocks and (2) which lists an entity of a built-in type may carry.

## Decision
1. Engine adapter contract 0.4.2, section 5.4: an adapter blocks a step it cannot build in full, rather than apply part
   of it, and takes a case off that list only when it builds that case in full. The reason code is
   `unsupported_value_type` unless a more specific one of 5.4 fits (`unique_or_index` for a uniqueness or an index; a
   step kind not supported at all is `unsupported_step_kind`). One exception, Q-961 option 1 (both founders,
   2026-12-24): a setting the adapter names in its own list of settings answered applied and not written may stay so,
   when the plan lists it in plain words before the owner approves; a "who may see this field" rule or a report filter
   that nothing enforces is refused, and an unnamed list on a built-in record is never on that list. Conformance case
   ADP-C-078.
2. On an entity mapped to a built-in engine record, an inline list is accepted only when the reviewed engine mapping
   names it (`parent.relation` and `parent.engineField` of a child entry whose parent is that entity) and it points to
   that child entry's entity. Every other inline list on such an entity is blocked by an adapter that builds on an
   engine (a list kept only in its own record is not built); an adapter with no engine behind it (the fake, the
   in-memory adapter) may keep it in its own record and apply it, and its export then lists it (section 5.4).
3. The example Blueprint is corrected first: its sales order list points to a new `sales_order_line` child entity. The
   compiled samples built from it are sealed again with the new hashes.

## Alternatives rejected
- Refuse every list on a built-in record: every sales order would be refused, although the engine already has its lines.
- Accept every list there: an invented list would be answered "applied" with nothing behind it.

## Consequences
- With the engine part of BPL-033, the engine adapter refuses at plan, readiness and execute every other inline list on
  a mapped entity (decision 2) and, by decision 1, an inline single reference on one, which it builds in no engine field.
  The trading template's `price_list.lines` (to `price_list_item`, which the mapping gives no parent) is refused, and the
  fixture used on the bench drops it until a mapping names it. Without that part, the engine adapter answers "applied"
  for such a list and writes nothing for it.
- ADP-C-078 checks one case. A green run proves nothing about a write on an engine: an adapter whose export reads its
  own record passes it while writing nothing there, as the engine adapter without its BPL-033 part does. The engine side
  is tested in `apps/engine`. The fake and the in-memory adapter keep such a list in their own record and pass by
  applying it, the second outcome that section 5.4 names.
- A single reference added later by `relation.add` is not a list: while the engine holds it as the adapter wrote it,
  the entity is removed, undone, rolled back and restored as before (decision 1: the undo is built in full).
- Building any other list, or lists added later by `relation.add`, stays refused until a plan row builds it (BPL-033
  leaves them as they are).
- What is built of Q-961 option 1: the engine adapter keeps its list in code and gives it for a plan
  (`unwritten_settings`, English only), and refuses a `visibleToRoles` rule that nothing enforces. Not built: the plan
  response has no place for the list, so no plan carries it and no screen shows it. Known departures today: a report's
  `filters` are not refused yet (written empty, still on the list); settings found only by an engine read are answered
  `applied` without being on the list (adapter README), so they are outside the exception. Until then the engine
  adapter answers its listed settings `applied`, as Q-961 lets the code stay.

## Open for a founder
Q-968 does not answer these. Eldon has answered neither. The partner has answered line 1 only (below); line 2 has no yes.
1. The lock on older sites. A site built before this rule with a list the mapping does not name (the trading template's
   `price_list.lines`), or with a single reference written inside a built-in record's definition (which the engine
   never held), can neither remove that record type nor roll back the revision that built it. Both are refused before
   any write; the site keeps working and every other plan applies. Taking the list off that site is refused too
   (`relation.quarantine` of a list, or of a reference the engine never held). The only way out is a new site built from a Blueprint without that list (or that
   reference): building again from the same Blueprint is refused. That includes the unchanged trading template, which
   still carries `price_list.lines`; measured on the simulated engine (plan of a sandbox build for Saudi Arabia), the
   template was refused before this rule too, at five other steps, and this rule makes `price_list` a sixth.
   The partner, 2026-12-29: "A for all" to a list of cards (issue 950, comment 8198821413). A for this line was: the
   lock on older test sites is accepted as it is, and the way out is a new site from a Blueprint without that list.
   Eldon's side is open.
2. Lines that go further than Q-968's words:
   - what counts as a list (kind `child_table` or `many_to_many`, or cardinality `many`);
   - "rather than apply part of it and answer applied" in section 5.4. As first written it clashed with Q-961 option 1
     (both founders, 2026-12-24), which lets listed settings be answered applied though nothing writes them. The text
     now takes Q-961's exception into 5.4, bounded to the adapter's own list and with what is not built named; that
     wording is Eldon's to accept;
   - section 5.4 lets an adapter with no engine behind it (the fake, the in-memory adapter) keep an unnamed list and
     apply it, where Q-968 says "block every other";
   - ADP-C-078 passes two outcomes (blocked, or applied and listed in the export) and the suite runs it on adapters
     that list only an older contract version;
   - the version is a patch, 0.4.2, though the engine adapter's behaviour changes with its BPL-033 part;
   - the six compiled samples sealed again and the suite's golden export hashes changed;
   - the consequences above (the reference exception, the fake keeping such lists, the bench fixture dropping
     `price_list.lines`, later lists staying refused);
   - the corrected sample's `sales_order_line` entity with two fields, item and quantity;
   - Eldon as owner of this record.

## Supersedes
none
