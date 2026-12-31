# ADR-0193: A workflow is replaced in one commit, and an old apply's undo that may give access needs its record

Status: Proposed
Owner: partner
Approved by: pending for this text. The behaviour follows the founders' answers: card 52, the partner, 2026-12-31, "A as
recommended for all" ([PR #950, comment 8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667));
Eldon's side: #1171 point 4, "build the one-step swap now"
([PR #950, comment 8236842663](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8236842663)), taken by
Eldon's side on Eldon's general word; Eldon has not read it. Q-961 option 1, both founders 2026-12-24 (see `docs/open-questions.md`). Neither founder has read this
text. Tier 3 (security, ADR-0164): two separate model reads, a RULES 42 security read, and the other side's approval of
the final head.

## Context
The engine keeps one active workflow (approval rule) per record type. Replacing one is two steps: the new one goes on and
the old one goes off. Card 52 asked that a replacement never leaves a record type without a workflow, at any moment, also
when the apply stops between its steps or is rolled back.

BPL-033 asks that no undo can give a role more than it had before the change, also for an apply that kept no record of
the site before it (ADR-0186 item 3).

## Decision
1. For plans applied through the engine adapter: inside a workflow deployment, the adapter saves the new workflow
   switched off, then switches the old one off and the new one on in one transaction, reads the type back with exactly
   one active workflow, and commits once. Anything else rolls back, and the old one stays on.
2. When a plan switches off the workflow the engine has on while the record holds exactly one other live workflow on that
   type, that one is written back in the same commit. The plan check counts the same where it knows which one is active.
3. A replacement plans in one plan, the new one first (the compiler's order). A plan that leaves a type with no workflow
   before it brings one on that type is refused at plan (`definition_conflict`). A plan that only switches a workflow off
   still plans.
4. A report with `filters` that nothing applies is refused at plan (`unsupported_value_type`, Q-961 option 1), unless the
   site already holds that report with the same definition except its labels.
5. The rollback of an apply that kept no record of the site before it (ADR-0186 item 3) refuses, before any write, every
   undo step that may give access. Every kind of undo step counts, also one added later, except the kinds known to give
   none. Counted today: a role written (its grants and record scope), a workflow or an approval written or switched off,
   a report written, a record type added or changed, a component step, and a field property that is not on the short list
   below (so `visibleToRoles`, `readOnly`, `hidden`, a link's target and a computed value count). The refusal is the
   existing one (`rollback_not_possible`, `undo_incomplete`, the pointers in `details.fields`). An undo step that brings
   back a field, an option, a relation or another element that an earlier change put aside (not this change) counts too.
   Not counted: a role or a report switched off; a location (unless an earlier change put it aside); a field, an
   option or a relation that this change put aside brought back, or one put aside; a field or an option reordered; a relation's property; a record type put aside;
   the settings; and a field's labels, required, default, options, type, unique, length, precision, minimum and maximum.
   A field or a relation brought back must equal the one put aside, which its own plan checks (`definition_conflict`).
   So without the record a wrong undo step of a kind not counted, at the right pointer or as an extra step, is not
   caught. The price: for some old changes the owner asks for a new change instead of one undo step.
6. A workflow step on a record type where the engine has a workflow on that the record does not hold live (made by hand
   or by another module) is refused at plan and on the engine before any write (`protected_subject`). It is read again
   in the transaction of the switch; one that appears only then stops the switch, and the run is held for a person
   (`recovery_required`). The adapter reads the names of the active workflows through its own engine session, not with the
   caller's rights; the caller gets only the refusal's code. A read that fails refuses.
7. The check on workflows that are not ours also looks at the name of a workflow step on every record type, on or off:
   the engine's workflow of that name must be one the record holds, live or put aside, on the type the record holds it
   on, with exactly that name. Otherwise the step is refused (`protected_subject`) at plan, on the engine before any
   write, and in the write's own transaction before its first write. A read that fails refuses.

## Alternatives rejected
- Change the guarded workflow engine itself: it serves other paths and its own recovery rule; the adapter holds the
  rule at the one place every plan of this kind passes.
- Keep replacements in two plans: rejected, card 52 asks for one step.
- End a stopped replacement in `recovery_required` without writing the old workflow back: rejected, card 52 asks for a
  workflow on the type at every moment.
- For item 5, judge the undo against the site as it is now: it cannot show that a role ends with no more than before the
  change. No customer is live, so no real apply loses its undo.

## Consequences
- A failed switch ends `recovery_required` with the old workflow active. Its outcome names the new definition left saved
  switched off, and says the old one is still on only when a read after the rollback shows it. The revert engine's
  switch-offs are written as before.
- The guarantee of items 1 to 3 is for plans applied through the engine adapter. A single step that moves a workflow to
  another record type leaves the first type with none, as before.
- A run stopped by a crash before the switch, or by a switch that failed, leaves the new definition saved switched off,
  which the record does not hold. A later step with that name is refused (item 7) until a person has removed it and
  settled the site (adapter README); the next run then applies. A workflow put aside by a compensation, a rollback or a
  replacement stays the record's.
- A simulated test file observes every commit; a real-engine module reads each commit from a second connection.
- An apply that kept no record and whose undo holds a step that item 5 counts is not rolled back by the adapter; a
  person makes a new change instead. This includes an apply that only added a workflow or an approval.
- The contract's note on 0.4.3 describes what such an apply is held to; this adapter holds it to more. Eldon's side may
  add item 5 to that note.

## Open for a founder
- ADR-0186 "Open for a founder" item 3 names Studio words for replacing a workflow in two plans; with this record that
  becomes one plan, the new one first (Eldon's lane).

## Supersedes
None. Adds to ADR-0186 item 3 for undo steps that may give access.
