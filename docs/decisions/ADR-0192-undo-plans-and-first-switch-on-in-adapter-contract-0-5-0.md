# ADR-0192: Undo plans, a corrected first switch-on and held jobs in adapter contract 0.5.0

Status: Proposed
Owner: eldon
Approved by: pending. No founder has read this text. It says what the two coordinators agreed in comments on
[PR #950](https://github.com/EldonsLogic/Orrery/pull/950). For points 1 to 8 that was Eldon's side on his general word of
2026-12-30 and the partner's side as its technical view. Points 9 and 10 have the partner's own answer (below, 2026-12-31).
The partner has also said yes to the rules in points 3, 4 and 11 and to "billed" = on a submitted invoice (point 9),
with "The record stays Proposed until its open points are settled" ([#950, comment 8260981736](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8260981736)).
Eldon has not read any of the eleven. Tier 3 (`/contracts`): both founders accept, and a security review by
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
   plan of the forward artifact says `cannotBeUndone` before anybody approves, at every version that such an adapter speaks.
4. **What cannot be undone goes first, in a plan of its own,** when the change also has a module step that can go back. This is
   a duty of the compiler. It refuses the one plan and names each such step (`CMP-ART-010`). A pure function gives both plans
   compiled, with the Blueprint revision in between, or neither (`compile_plans`). Each plan has its own approval, and the
   revision in between is approved and stored like any other. The site can still refuse the second plan when the first has run
   (open work, a value the adapter cannot build). The first one then stays, for good. So the owner is told that before the
   first approval, and the site is asked before it what it can already answer: `compile_plans` gives a question for that beside
   the plans (`ahead`, engine-adapter.md 9.5). What was agreed names the switch-on only; a switch-off and
   a changed setting are treated the same, because their rollback is worth as much. A step that needs the rest of the change
   cannot go first and is refused (`CMP-ART-011`); it goes last, and the module change can then no longer be rolled back. A step
   beside it that stands on its own still goes first.
5. **Every step has its other half in the undo,** else a 0.5.0 artifact is refused before it runs.
6. **A first switch-on that was undone may come on with corrected settings** (amends the consequence "a module that was
   switched off comes back as it was"). Only when no run that finished ever had the module on, every try was undone to its
   end, and nothing on the site can hold what the old settings meant. `marketing`, `manufacturing` and `projects` with
   billing keep the old rule. ADR-0187 open point 3, a module whose old definition is no longer valid, stays open.
7. **A right that was taken away does not come back with an entity** that is removed and added again while its module is off,
   its range included (amends decision 10). It is compared with every range the role had since the entity left, also one that
   was widened again later.
8. **Jobs of a module are held while the site is being changed or waits for a person** (amends decision 10). A list in
   engine-adapter.md 5.6.7 says what keeps running.

9. **The billing of `projects` cannot be turned off while there are unbilled hours** (Q-1038; goes further than ADR-0187 open
   point 4). A `module.configure` whose `before` has `timesheets.billable` true and whose `after` does not is refused with
   `subject_in_use`, in a rollback as well. The undo of a failed run is never refused. The company bills those hours or
   marks them as not billable. An hour is billed only on a submitted invoice, and an adapter that cannot tell refuses. The
   partner said yes to "billed" = on a submitted invoice (below); the sentence is the author's, and Eldon has not read it.
10. **Team review without a module change** (ADR-0187 open point 2, answer (a); amends its decisions 3 and 6). While
    `manufacturing` is on, a plan that reaches one of its entities asks for a team review, whatever its version. So such a
    plan does not keep its exact bytes: the two flags change, and with them its hash. Every other plan keeps its bytes.

11. **What stays is counted at the end of every run that leaves a module off** (goes further than ADR-0187 open point 4, which
    names the undo of a failed run). `keptDocuments` is there for a plan and a rollback that ended `applied` too, and for the
    unbilled hours when the billing of `projects` ended. A run that cannot write the record of them does not stand. Asked for by
    the partner's side in its review of [#1215](https://github.com/EldonsLogic/Orrery/pull/1215#pullrequestreview-6574558800)
    (findings 1 to 3, with the version rule in point 3 and the question in point 4). The partner said yes to the
    rule (below); the wording is the author's, and Eldon has not read it.

Who said yes to points 9 and 10: the partner, typed by the partner on 2026-12-31, "A as recommended for all"
([comment 8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667), cards 44 and 74). For Eldon's side
the coordinator, on Eldon's general word of 2026-12-30: point 10 with ADR-0187
([8236432489](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8236432489)), point 9 in
[8248115460](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8248115460). Eldon has not read them one by one.

Who said yes to points 3, 4 and 11 and to "billed": the partner, typed on 2026-12-31, "A as recommended for the opened cards";
for this record the comment says: "yes to the rules in points 3, 4 and 11 and to "billed" = on a submitted invoice. The record stays
Proposed until its open points are settled" ([#950, comment 8260981736](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8260981736)).
No answer of Eldon on point 11 or on the meaning of "billed" is recorded.

The exact text is in [engine-adapter.md](../../contracts/engine-adapter.md) 5.3, 5.4, 5.6, 5.6.4, 5.6.6, 5.6.7, 5.7, 5.9, 9.4 to
9.6 and ADP-C-086 to ADP-C-090.

## Alternatives rejected
- Allow the billing to go off and count the hours for a person (Q-1038 (B)): less work, but earned money can be lost from view.
- Let `apply` run the stored undo: then two operations undo a change, and only one of them keeps the site's history.
- Refuse the plan of every undo: less work, but the person at the gate then sees a refusal for a rollback that would pass.
- Corrected settings whenever no unfinished document stayed (Eldon's side's first wording): a cancelled document or a stored
  value could still carry the old meaning. The partner's side named the stricter condition, and it was taken.
- Refuse a right on every entity that no mapping names (Eldon's side's first wording): the trading template gives rights on
  such entities, so it would have refused what has to pass.
- Let `compile_blueprint` return two artifacts: every caller would have to handle a pair, and one that did not could approve
  or apply half of it. A refusal cannot be overlooked, and whoever wants two plans asks another function for them.
- Offer the revision in between alone: a caller could have the first plan approved and run, and learn only then that the second
  one does not compile.
- Put the step first inside one artifact: the undo of a plan runs whole, so the order inside it changes nothing.
- Number the target anew when no number is free: an approval is for its hash, so it would no longer be for this target.
- Bring what the first steps need into the first plan as well: more would then be impossible to undo than the person asked for,
  and the module itself can be what they need.
- Switch on first and make the field longer afterwards: a rollback works on the newest plan only, so the switch-on would be
  stuck behind a plan that cannot go back.

## Consequences
- An adapter that lists 0.5.0 stores the digest of the inverse of each artifact it applied, which runs put a module aside,
  and which ranges a role had since an entity was removed.
- A rollback of a plan that only makes a text field longer, which passed at the gate before, is refused by such an adapter at every
  version. A person handles it.
- `carriedOutBy` is in answers at 0.5 only. A plan without a module change keeps its older version, so whoever shows its undo
  goes by the `kind` of the artifact. An adapter without 0.5 says neither field; there `risk.irreversibleSteps` of the artifact
  and of its inverse tells it.
- A caller that states an older version gets the field `cannotBeUndone` from an adapter that lists 0.5.0. Every caller in this
  repository checks answers against the one schema file that has it.
- A change that compiled as one plan before, with a module step and a step that cannot be undone, is refused now. No screen can
  make one today: Studio edits neither fields nor modules, and the publisher compiles first builds only. Whoever builds
  that screen shows the two plans, asks for both approvals, and says before the first that it cannot be undone and that the
  second can still be refused.
- An adapter still judges an artifact that has both, because nothing proves to it who made it: `cannotBeUndone`, and no rollback.

## Open
All of these are to be answered before an adapter for a real engine lists 0.5.0. None can happen today.
- Are new e-invoices signed while a site is being changed ([Q-1039](../open-questions.md))?
- A credit note reverses the invoice of a billed hour. Is the hour unbilled again, and does it then hold the billing on? Today it
  counts as billed, because its invoice is submitted.
- A field setting that opens a field, such as `readOnly` taken away, passes while the module of its entity is off. 5.6.6 speaks
  of role steps only, and a role that may change the record can then change that field as well. Should it wait like a right?
- Can a real engine hold or end the jobs of one site (5.6.7)? UNVERIFIED.

Answered on 2026-12-31: e-invoices that are already signed are still sent while a site is being changed, and after a restore no
e-invoice is sent until a person has checked ([Q-1039](../open-questions.md); the partner in [#950, comment 8260981736](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8260981736);
Eldon's side by the coordinator on Eldon's general word, for the first half only, not read by Eldon).

The contract stays at 0.5.0, without a patch step: rule 1 of [contracts/README.md](../../contracts/README.md) says what a patch, a minor and a
major number mean and asks for no step inside a draft version, a patch is for a clarification while this fills an open point, and 0.5.0 itself
takes these answers as long as no adapter used by a customer lists it (Context).

## Supersedes
none (amends ADR-0187, Proposed, in the points named above)
