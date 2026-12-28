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
1. Engine adapter contract 0.4.2, section 5.4: an adapter gives `unsupported_value_type` for a step it cannot build in
   full, rather than apply part of it, and takes a case off that list only when it builds that case in full.
   Conformance case ADP-C-078.
2. On an entity mapped to a built-in engine record, an inline list is accepted only when the reviewed engine mapping
   names it (`parent.relation` and `parent.engineField` of a child entry whose parent is that entity) and it points to
   that child entry's entity. Every other inline list on such an entity is blocked.
3. The example Blueprint is corrected first: its sales order list points to a new `sales_order_line` child entity. The
   compiled samples built from it are sealed again with the new hashes.

## Alternatives rejected
- Refuse every list on a built-in record: every sales order would be refused, although the engine already has its lines.
- Accept every list there: an invented list would be answered "applied" with nothing behind it.

## Consequences
- The real adapter refuses, at plan, readiness and execute, every other inline relation on a mapped entity; the
  trading template's `price_list.lines` (to `price_list_item`, which the mapping gives no parent) is refused, and the
  fixture used on the bench drops it until a mapping names it.
- A mapped entity whose record holds any other list can no longer be removed or rolled back: its undo would be the
  refused step. That covers a site built before this with such a list; a plan that does not touch it still applies. A
  single reference added later by `relation.add` is not a list: while the engine holds it as the adapter wrote it, the
  entity is removed, undone, rolled back and restored as before (decision 1: the undo is built in full).
- The fake and the in-memory adapter keep such a list in their own record and pass ADP-C-078 by holding it in full.
- Building any other list, or lists added later by `relation.add`, stays refused until a plan row builds it (BPL-033
  leaves them as they are).

## Supersedes
none
