# ADR-0197: On a customer's site a new field comes with its reorder, and a workflow changes only through the adapter

Status: Proposed
Owner: partner
Approved by: pending. Neither founder has read or answered this text. Tier 3 (BPL-050, PR #1250): a security review
under RULES 42 and the other side's approval of the final head.

## Context
A Blueprint keeps the order of an entity's fields, and the owner approves a change with that order in it. The compiler
derives a `field.reorder` for every field added to a type present in both revisions (ADR-0072 item 5, schema 0.2.0 and
later). Without one, the engine places the new field by its own rule, which can differ from the approved order.
The engine adapter checks every workflow write (ADR-0051, ADR-0193): one live workflow per type, no workflow it does not
hold touched. This record makes the adapter the only way a workflow changes on a customer's site.

## Decision
1. **A new field on a type the site holds needs its reorder.** It holds on the engine adapter in production
   (`CHANGE_ENGINE_ENV` names no dev or test machine), for artifacts of schema 0.3.0 and later. A `field.add` of a new field to an entity the site's record already
   holds, with no `field.reorder` of that entity's field list in the same artifact, is `blocked` with
   `definition_conflict`. It is judged on the forward at plan and at the apply's own plan check, and on the stored
   inverse at rollback; a rollback it refuses writes nothing. A restore of a field the record keeps aside, and a field
   of an entity the same artifact adds, are not judged. Neither are schema 0.1.0 and 0.2.0 artifacts nor an adapter
   outside production (for those the adapter README says how the engine places a field until the first reorder of its
   type).
2. **A workflow on a customer's site changes only through the adapter.** Inside the engine, unless `CHANGE_ENGINE_ENV`
   names a dev or test machine (unset, unknown or unreadable counts as production), the direct workflow deploy refuses
   before any workflow write (`DIRECT_WORKFLOW_CLOSED`, `adapter_only`), also when reached through the general change
   endpoint, and the revert of a direct workflow deployment refuses before its hold (`direct_workflow_revert_closed`). A
   workflow deployment the adapter made was already refused by that revert (`adapter_rollback_only`). Rights and site
   checks run first, as before. No request value or header decides it.

Why: the place of a field is part of what the owner approved, so no change may leave it to the engine. One way in means
one set of checks for every workflow write: one live workflow per type, the record's own workflows only, a rollback
that undoes the whole change.

## Alternatives rejected
- Let the engine place the new field and fix it at the next reorder: the site would differ from the approved Blueprint
  in between.
- Two ways to change a workflow on a customer's site: two sets of checks to keep equal.

## Consequences
- Cost: a hand-made artifact that adds a field without its reorder is refused in production; the way on is to add the
  reorder, as the compiler does. Every change to a workflow on a customer's site is a Blueprint change applied through
  the adapter.
- A workflow that the direct endpoint put on a machine that now runs as a customer's site is no longer reverted by that
  endpoint. If it has the name and type of a workflow the record holds, the next approved change of that workflow
  through the adapter writes the Blueprint's definition over it (read in the code, not run). If the record does not hold
  it and it is on, every workflow step on its type is refused (`protected_subject`) and this code has no way back: a
  person stops and asks both founders; no plan row covers it yet. One that is off and has another name does not stop
  the adapter's steps and stays on the engine as it is.
- Follows, by Eldon's side, in contract 0.6.0 after this pull request and #1244: the contract sentence for item 1, its
  conformance case, and the sample `contracts/examples/compiled-artifact-v0-3-add-field.json` with its reorder. Until
  then the contract covers item 1 by "the adapter's guardrails" (engine-adapter.md 5.3).

## Supersedes
none
