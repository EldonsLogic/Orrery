# ADR-0192: Undo plans, a corrected first switch-on and held jobs in adapter contract 0.5.0

Status: Proposed
Owner: eldon
Approved by: pending. No founder has read this text. It says what the two coordinators agreed in comments on
[PR #950](https://github.com/EldonsLogic/Orrery/pull/950): Eldon's side on his general word of 2026-12-30, the partner's side as
its technical view ("the partner has not been asked"). Tier 3 (`/contracts`): both founders accept, and a security review by
a different model (RULES 42).

## Context
[ADR-0187](ADR-0187-module-steps-compiled-artifact-0-5-0.md) (Proposed) brings module steps into the adapter contract. While
the test adapter learned them, places came up where its text says nothing, or where doing as it says leaves an owner stuck.
No adapter used by a customer lists 0.5.0, so the answers go into 0.5.0 itself. ADR-0187 stays as it is; this record amends
it in the points named here.

## Decision
1. **A switch-off waits for the storage gate too** (amends decision 4, which names only on and change). The rollback of a
   switch-on is a switch-off, so it needs the gate approval as well. The undo of a failed run never waits for the gate.
2. **An undo is planned as what it is.** Only the stored inverse of the artifact the site is on counts, by its digest. Its
   plan is judged like the rollback and says `carriedOutBy: rollback`. Any other undo is refused with `undo_not_current`, and
   `apply` refuses every undo.
3. **An undo step that is not reversible refuses the rollback** (amends decision 5, which speaks of the forward step). The
   plan of the forward artifact says `cannotBeUndone` before anybody approves.
4. **What cannot be undone goes first, in a plan of its own,** when a change also switches a module on. This is a duty of
   the compiler. It is not built yet.
5. **Every step has its other half in the undo,** else a 0.5.0 artifact is refused before it runs.
6. **A first switch-on that was undone may come on with corrected settings** (amends the consequence "a module that was
   switched off comes back as it was"). Only when no run that finished ever had the module on, every try was undone to its
   end, and nothing on the site can hold what the old settings meant. `marketing`, `manufacturing` and `projects` with
   billing keep the old rule. ADR-0187 open point 3, a module whose old definition is no longer valid, stays open.
7. **A right that was taken away does not come back with an entity** that is removed and added again while its module is off,
   its range included (amends decision 10).
8. **Jobs of a module are held while the site is being changed or waits for a person** (amends decision 10). A list in
   engine-adapter.md 5.6.7 says what keeps running.

The exact text is in [engine-adapter.md](../../contracts/engine-adapter.md) 5.3, 5.4, 5.6, 5.6.4, 5.6.6, 5.6.7, 5.7, 5.9, 9.4 to
9.6 and ADP-C-086 to ADP-C-088.

## Alternatives rejected
- Let `apply` run the stored undo: then two operations undo a change, and only one of them keeps the site's history.
- Refuse the plan of every undo: less work, but the person at the gate then sees a refusal for a rollback that would pass.
- Corrected settings whenever no unfinished document stayed (Eldon's side's first wording): a cancelled document or a stored
  value could still carry the old meaning. The partner's side named the stricter condition, and it was taken.
- Refuse a right on every entity that no mapping names (Eldon's side's first wording): the trading template gives rights on
  such entities, so it would have refused what has to pass.
- Switch on first and make the field longer afterwards: a rollback works on the newest plan only, so the switch-on would be
  stuck behind a plan that cannot go back.

## Consequences
- An adapter that lists 0.5.0 stores the digest of the inverse of each artifact it applied, which runs put a module aside,
  and which ranges a role had since an entity was removed.
- A rollback of a plan that only makes a text field longer, which passed at the gate before, is refused by such an adapter at every
  version. A person handles it.
- `carriedOutBy` and `cannotBeUndone` are in answers at 0.5 only. A plan without a module change keeps its older version, so
  whoever shows it reads the artifact: its `kind`, and `risk.irreversibleSteps` of it and of its inverse.
- The compiler still puts a switch-on and a step that cannot be undone into one artifact (decision 4). Until that is built such a
  plan says `cannotBeUndone`, and its rollback is refused.

## Open
- May a plan turn the billing of `projects` off while unbilled hours are there ([Q-1038](../open-questions.md))? It goes further than
  ADR-0187 open point 4, and a founder has to accept it.
- Are e-invoices that are already signed still sent while a site is being changed ([Q-1039](../open-questions.md))?

## Supersedes
none (amends ADR-0187, Proposed, in the points named above)
