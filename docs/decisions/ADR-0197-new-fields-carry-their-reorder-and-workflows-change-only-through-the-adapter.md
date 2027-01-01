# ADR-0197: On a customer's site a new field comes with its reorder, and fields, properties and workflows change only through the adapter

Status: Proposed
Owner: partner
Approved by: pending, Eldon's word on item 1 is open. The partner, typed 1 January 2027, "A for all opened cardes
approved", which their post lists for this record as "yes, with the wider text in #1263"
([comment 8281570045](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8281570045)); a choice on recommendation, not
a read. Eldon, by button, 1 January 2027, "Yes, only the checked route (Recommended)", to "Sam's #1263 (ADR-0197): on a
customer's live system, should fields, settings and workflows change only through our checked route, with every direct
change refused? Consequence: a direct change made before this can't be undone with a button any more; someone would have
to ask you and Sam. We have no live customers yet. Reports keep their own direct route. Sam already said yes."
([comment 8282623504](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8282623504)); a click, not a read. Item 1 was
not in that question: the comment says that two smaller points, the new-field rule for every artifact schema and
`relation.add` not judged, were found right by their model's read and that their side has no objection.
Added by PR #1267 after both answers and not put to either founder: the wording of item 3, and under Consequences the
sentences on a workflow the record does not hold live and on ADR-0193. Tier 3 (BPL-050, PRs #1250, #1263 and #1267): a
security review under RULES 42 and the other side's approval of the final head.

## Context
A Blueprint keeps the order of an entity's fields, and the owner approves a change with that order in it. The compiler
derives a `field.reorder` for every field added to a type present in both revisions (ADR-0072 item 5, schema 0.2.0 and
later). Without one, the engine places the new field by its own rule, which can differ from the approved order.
The engine adapter checks every workflow write (ADR-0051, ADR-0193): one live workflow per type, no workflow it does not
hold touched. It checks every field and property write the same way: only fields it placed, its record kept right, an
undo that asks for approval. This record makes the adapter the only way the change endpoints allow a field, a property or a
workflow to change on a customer's site.

## Decision
1. **A new field on a type the site holds needs its reorder.** It holds on the engine adapter in production
   (`CHANGE_ENGINE_ENV` names no dev or test machine), for every artifact schema that adapter takes: 0.3.0, and 0.1.0,
   which reaches it on a sandbox site only (it does not take 0.2.0). A `field.add` of a new field to an entity the
   site's record already holds, with no `field.reorder` of that entity's field list in the same artifact, is `blocked`
   with `definition_conflict`. It is judged on the forward at plan and at the apply's own plan check, and on the stored
   inverse at rollback; a rollback it refuses writes nothing. A restore of a field the record keeps aside, and a field
   of an entity the same artifact adds, are not judged, and neither is an adapter outside production (for it the adapter
   README says how the engine places a field until the first reorder of its type). A `relation.add` is not judged: it
   leaves the order of the record's fields on the engine as it was.
2. **A field, a property or a workflow on a customer's site changes only through the adapter.** Inside the engine,
   unless `CHANGE_ENGINE_ENV` names a dev or test machine (unset, unknown or unreadable counts as production):
   - the direct workflow deploy refuses before any workflow write (`DIRECT_WORKFLOW_CLOSED`, `adapter_only`), also when
     reached through the general change endpoint;
   - the direct field endpoint and the direct property endpoint (also reached through the general change endpoint)
     refuse before anything is written (`DIRECT_CHANGE_CLOSED`, `adapter_only`);
   - the revert endpoint refuses the undo of a direct deployment of these kinds before its hold: a workflow with
     `DIRECT_WORKFLOW_CLOSED` (`direct_workflow_revert_closed`), a field or a property with `DIRECT_CHANGE_CLOSED`
     (`direct_change_revert_closed`), with nothing written.
   A deployment the adapter made is refused by that revert earlier, whatever its kind (`adapter_rollback_only`), and an
   unknown id is `DEPLOYMENT_NOT_FOUND`. Rights and site checks run first, as before (the field endpoint also runs its
   zone rules first). No request value or header decides it.
3. **Reports keep their direct endpoint and its undo on a customer's site** until both founders decide otherwise.
   Eldon's question of 1 January 2027 says "Reports keep their own direct route"
   ([comment 8282623504](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8282623504)); the partner's card on
   this record recommended the same for now, answered with "A for all opened cardes approved" (their post,
   comment 8281570045, names the record, not this point). They go back by
   their own checks (adapter README, "The direct report endpoint does not write over a report it did not make").

Why: the place of a field is part of what the owner approved, so no change may leave it to the engine. One way in means
one set of checks for every field, property and workflow write: the record's own fields and workflows only, one live
workflow per type, a rollback that undoes the whole change.

## Alternatives rejected
- Let the engine place the new field and fix it at the next reorder: the site would differ from the approved Blueprint
  in between.
- Two ways to change a field, a property or a workflow on a customer's site: two sets of checks to keep equal.
- One rule for a direct change and another for its undo: two rules to keep equal.

## Consequences
- Cost: a hand-made artifact that adds a field without its reorder is refused in production; the way on is to add the
  reorder, as the compiler does. Every change to a field, a property or a workflow on a customer's site is a Blueprint
  change applied through the adapter.
- A field or a property change that the direct endpoints made on a machine that now runs as a customer's site has no
  undo through the revert endpoint. What the adapter does with it (read in the code, not run): a field it did not place
  (a custom field the direct endpoint made, or one shipped with the engine) it does not change, hide or restore, and it
  refuses an add of a field with that name (`protected_subject`, BPL-033 slice 2), so such a field and a direct property
  change on it stay on the engine as they are; to take them back, a person stops and asks both founders; no plan row
  covers it yet. A direct property change on a field the adapter placed is written over by the next approved change of
  that property through the adapter.
- A workflow that the direct endpoint put on a machine that now runs as a customer's site has no undo through the
  revert endpoint. If it has the name and type of a workflow the record holds live (only a live one counts), the next
  approved change of that workflow through the adapter, an upsert, writes the Blueprint's definition over it (read in the
  code, not run); no other step rewrites it. A workflow under the name a step writes that the record does not hold
  (live or put aside) on that type under that name refuses that step, whether it is on or off (`protected_subject`,
  ADR-0193 item 7). Where the direct
  deploy runs (a dev or test machine), it switches off the workflow that was on for the type, so after one under a new
  name the approved workflow is off and only the direct one is on. If a direct workflow is on and the record does not
  hold it live (one the record does not hold, or one the record holds put aside that the direct endpoint switched on
  again), every workflow step of the adapter on its type is refused (`protected_subject`) with nothing written, and
  this code has no way back: a person stops and asks both founders; no plan row covers it yet. What holds now against
  ADR-0193 (a definition a stopped switch left saved, which a person removes before the site is settled): neither case
  has a way back in code; in both a person acts by hand, and for a workflow the direct endpoint left, only after both
  founders agreed. A workflow the direct
  endpoint made that is off and has another name does not stop the adapter's steps and stays on the engine as it is.
- Follows, by Eldon's side, in contract 0.6.0 after this pull request and #1244: the contract sentence for item 1, its
  conformance case, and the sample `contracts/examples/compiled-artifact-v0-3-add-field.json` with its reorder. Until
  then the contract covers item 1 by "the adapter's guardrails" (engine-adapter.md 5.3).

## Supersedes
none
