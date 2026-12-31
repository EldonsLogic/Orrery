# ADR-0187: Module steps in compiled artifact and adapter contract 0.5.0

Status: Proposed
Owner: eldon
Approved by: pending. No founder has read or accepted this text. Both have said only that compiling modules into files
may be built now: Eldon by button on 2026-12-30, "Yes, files only (Recommended)"
([comment 8230154294](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8230154294)), and the partner on
2026-12-30 19:02Z with the letter "A" for BPL-061, files only
([comment 8231591221](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221); the words beside the
letter are the coordinator's). The answers under Open are not an acceptance of this record. Tier 3 (`/contracts`,
ledger flag): both founders accept, and a security review by a different model (RULES 42).

## Context
A Blueprint can switch on four modules, `crm`, `projects`, `manufacturing` and `marketing` ([ADR-0079](ADR-0079-engine-core-modules-in-the-blueprint.md)).
The compiler refuses every one of them (`CMP-ART-001`), because the compiled artifact has no step kind, subject or phase
for a module. BPL-061 asks for that support. Artifact 0.4.0 ([ADR-0115](ADR-0115-backward-only-step-references-compiled-artifact-0-4-0.md))
gives the order this one builds on. ADR-0079 and ADR-0115 are both still Proposed, so accepting this record means
accepting them too.

## Decision
1. **Three step kinds, artifact and adapter contract 0.5.0.** `module.enable` (whole new node), `module.configure`
   (whole node before and after) and `module.disable` (whole old node), one step for each module, with subject kind
   `module`. The four modules are named in the schema; a fifth is refused until it has a ledger rule here.
2. **Order.** 0.4.0's phases with on and change as phase 11, before the reports, and off as phase 14, after the reports
   are gone. The older versions keep their tables and cannot carry a module step.
3. **Only where it is understood.** The compiler emits 0.5.0 only when the target adapter lists it and the diff touches
   `/modules`. Every other plan keeps its exact bytes; a module change for an adapter that does not list it stays refused.
4. **Storage review.** On and change always count as adding storage, off never, and an adapter always holds the first two
   for the storage gate. The person there therefore sees every module change, also one that only renames a label.
5. **What cannot be undone exactly.** A swapped component, a concept bound to another entity or unbound, a stage whose
   kind changes, a task status whose engine status changes: `reversible: false`, so automatic rollback refuses it. The
   adapter checks that flag against the two nodes. Switching a module off, or dropping a stage, status, source or
   reason, keeps the data and can be undone. The undo mirrors the forward part module by module.
6. **Ledger, stock and tax.** Nodes are copied word for word and no figure is computed. In an artifact that changes a
   module, `touchesLedgerOrTax`, and with it team review, is set when a step of it is on `manufacturing` or an entity it
   binds, on `projects` that bills hours, or on a module with a ledger or tax component on it or on one of its entities.
   The schema refuses a `manufacturing` step, and a `projects` step that bills hours, without the two flags. A plan that
   changes no module keeps its older version and its older rule (decision 3), so this rule does not reach it: open
   point 2.
7. **Export.** `modules` joins `export_config` as an object by module key, left out when no module is on, so the export
   of every site without modules keeps its bytes. Provenance is not exported.
8. **Comparing.** Two module nodes are compared without their provenance, because a change of provenance alone gives no
   step and the site may hold an older one. The same comparison serves `before`, "the same definition" when a module is
   switched on again, and the read-back after a change.
9. **Concept of a new entity.** The `entity.add` of an entity that a module binds carries the concept ids
   (`params.concepts`), because the adapter picks the engine record by concept and that step runs before the module step. The adapter blocks the
   step when the two do not name the same concepts, one missing or one too many.
10. **What stops and what stays while a module is off.** engine-adapter.md 5.6.6 has one rule each, with one owner, for
    screens and assistant tools, reports, jobs, sends, role grants and shared records, postings, and data.
11. **Nothing half known.** An adapter blocks a module node with a key, value or setting it does not know or cannot
    build. `manufacturing` stays blocked until BPL-058 says how its settings reach the certified component, and `projects`
    that bills hours (`timesheets.billable`, `timesheets.invoicingComponent`) until BPL-057 does.

The exact text is in [engine-adapter.md](../../contracts/engine-adapter.md) 4.3, 5.1, 5.6, 5.6.6, 5.8, 9.3 to 9.7 and
ADP-C-079 to ADP-C-081, and in [compiled-artifact.schema.json](../../contracts/compiled-artifact.schema.json).

## Alternatives rejected
- Reuse `component.configure` with property `/modules/crm`: no contract change and faster, so the cheap one. An adapter
  that does not know modules could take the step for an ordinary parameter and answer "done". A new kind is refused.
- One step for each setting or stage: settings depend on each other (job cards need operations), so a run that stops
  half way leaves a module that is not valid.
- Only the new node on a change: then neither a reader nor the adapter can tell from the step what cannot be undone, or
  that the site has drifted.
- Let bpdiff give one op for each module: it would change its hashes and impact rules for no gain; a step may already
  repeat an op since 0.4.0.
- `ddlImpact: none` for a change without storage: the artifact cannot know, because the adapter owns that storage.

- Let the adapter find the concept of a new entity in the engine mapping by entity id: engine-mapping.md forbids choosing
  the record from the entity id. Let it read ahead to the module step: every step is planned against the site as the
  earlier steps leave it (engine-adapter.md 5.3), and this would be the one exception.

## Consequences
- 0.5.0 is a breaking minor bump (contracts README rule 1). The schema `$id` moves to `compiled-artifact:0.5.0`; the two
  adapter tests that named the old id moved with it. Artifacts 0.1.0 to 0.4.0 stay valid, and an adapter that lists none
  of this answers `capabilities` as before.
- Files only. No adapter lists 0.5.0, so nothing here can be applied to a customer's system. The engine adapter lists
  0.3.0 at most; the partner's side has to take up 0.4.0 and then 0.5.0 before a customer uses a module.
- A change stores the module node four times, undo included. The largest example module is 3.6 KB; the 1 MiB limit
  refuses with `CMP-ART-003`.
- A module that was switched off comes back as it was; switched on again with other settings it is refused
  (`definition_conflict`), and the owner changes it in a next plan. This is the existing restore rule (5.6). It does not
  always work: open point 3.
- While an artifact that switches `crm` and `marketing` off runs, `marketing` stays on until its own step has run. An
  artifact that switches off `crm` alone while `marketing` is on is blocked. When a run that switched both off fails, its
  undo goes back through the same state and switches `marketing` on before `crm`. The adapter does not refuse that: the
  site has to be on its base revision at the end, or it is `recovery_required`.
- A concept cannot be bound to an entity that the site already holds as a custom record: the step is blocked, because
  records are never moved. A company that first built its own list, for example of leads, cannot bind that list to the
  module. It binds a new entity, and the old records stay in the old list.
- Switching on is marked as a step that can be undone, also for `manufacturing` and for `projects` that bills hours. The undo
  switches the module off and leaves every stock and ledger entry that was posted while it was on; a person corrects those
  with correcting entries (engine-adapter.md 5.6 class 3, 5.6.6 rule 6).
- For every artifact version, only a module step may point at or below `/modules`. No compiler made another. Before this
  rule a hand-made `component.configure` of `/modules/crm` was valid, and the adapters answered `applied` with nothing
  about the module in the export. The engine adapter has no schema validator on its image, so it has to add the check.
- A plan and a preview do not say that a step cannot be undone, as for every irreversible step today. The Studio screen
  reads it from the artifact.

## Fit with ADR-0186 (#1171, Proposed, not merged)
Both hold for a rollback. A step marked `reversible: false` is refused first (`irreversible_step`, 5.7); then ADR-0186
refuses one that would leave part of the change (`undo_incomplete`). A module the undo switches off is in `retained`, so
it does not count as left behind. Neither record compares `provenance`. ADR-0186 raises the adapter contract to 0.4.3.
Whoever merges second joins the version line and the list of changes: if #1171 goes first this one stays 0.5.0, and if
this one goes first #1171 becomes the next 0.5 patch.

## Open
Eldon's side has an answer to each point, taken by the coordinator on Eldon's general word of 2026-12-30 23:52
([comment 8236432489](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8236432489)); not read or answered one by
one; can be changed. Two parts were taken later on the same word and are not in that comment: the narrower exception in
point 1, which replaces the comment's wider wording, and the undo of a failed run in point 4. Point 1 is Eldon's. Points 2
to 5 are for both founders. The partner said yes to them as recommended on 2026-12-31, "A as recommended for all"
([comment 8250066667](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8250066667), card 44); Eldon has not read
them. Point 1 is built as in (a), in the second change of BPL-061, and point 2 as in (a), in the third. Until an answer to the
others is built: 3 is refused, as in (c); 4
cannot come up, because an adapter blocks `manufacturing` and `projects` that bills hours (decision 11); 5 is as in (a).

1. **One mapping for two revisions (Eldon; built as in (a), engine-mapping.md rule 11, `CMP-MAP-013`).** Before, the
   compiler held one engine mapping against the base and the target, as it still does for a plan that changes no module. Its
   concepts have to equal the binding of both (`CMP-MAP-010`), and every entity it maps has to be in both (`CMP-MAP-002`),
   so with one mapping, switching a module on or off in a live plan, or rebinding a concept, is refused before any step is
   made (`test_cmp_modules.py` pins this). Every way out but (d) lets something through that was refused before:
   - (a) Each revision brings its own mapping, only for a plan that changes a module, and passes every gate with it. The
     compiler compares the two: what both revisions have (entities, fields, roles and grants, operations, settings of a
     module) must be mapped the same in both, its concepts apart. One exception: an entry may be missing on one side only
     when every concept it carries is bound only by a module that this revision does not have, and the mapping schema does
     not allow the entry without a concept. The records stay where they are, and the entry comes back unchanged with the
     module. Anything else is refused. An entry that can stay without its concept stays, mapped the same: `customer`, which
     sales use, does not go when `crm` goes off.
     The exception is needed because an entity stays when its module goes off, while the schema takes an entry with several
     engine records, with none, or without a mapped field only together with a concept: in the example `crm_activity`,
     `messaging_campaign`, `email_campaign`, `bom`, `subcontracting_order` and `subcontracting_receipt`.
     What goes: that one mapping covers both revisions. Two different entries for something that only one revision has are
     then possible. The compiler cannot see an entry that comes back changed, so the adapter blocks it: another engine
     record, another place for a field, another `ledgerEffect`, `kind` or `submittable`, another `humanFloor` on an
     operation on it, a grant with other actions or field masks, or another `unmapped` line. The same holds for the module's
     settings and `marketingAudience`, which the compiler compares only as far as the mapping without the module still has
     them. A role that the Blueprint changed while the module was off is granted as the newest revision states it, and
     nothing comes back wider than that (engine-adapter.md 9.4 item 8). Such an entry's concept cannot move to another
     entity while its module stays on.
     Recommended, for security and correctness; it is the most work.
   - (b) As (a) without the comparison. What goes as well: a mapped field that changes its type, or is pointed at another
     engine field between the revisions, passes both gates, and nothing in the artifact shows it (tried in review
     6566691356). This is the cheap way.
   - (c) One mapping whose concepts may fit either revision. What goes: the gate no longer proves that a revision's
     binding is the mapping's.
   - (d) Nothing changes, and no module can be switched on or off in a live plan.

   Eldon's side: (a). Security and correctness. Not the cheap one. The exception in this narrow form is Eldon's side too,
   taken on the general word of 2026-12-30 23:52, for correctness. The compiler has the rule
   (`mapping_conflicts`), and its tests switch between every set of the four modules; `module_samples.py` has the adapter's
   part as code, for the test adapter to take over.
2. **Team review for plans that change no module (both; built as in (a)).** Before, with `manufacturing` on,
   a new field on `item` compiled as 0.4.0 with both flags false. (a) The compiler applies decision 6 to every version once a revision has
   modules: more team reviews, and those artifacts change their bytes, which decision 3 then has to say. Recommended, for
   security and correctness. (b) It stays as it is, and only a module change asks for the review.

   Eldon's side: (a), such plans also wait for a team review once a module is on. Correctness. Not the cheap one. The
   compiler change, and turning around the test that pinned the rule before, came with the third change of BPL-061.
3. **A module that cannot come back (both).** Switched on again it needs its old definition. When a role or warehouse in
   it is gone, the old one is not valid and any other is refused. (a) A later contract version lets `module.enable` carry
   another definition where the difference is one that `module.configure` could undo exactly, and blocks the rest.
   Recommended, for correctness. (b) A person puts the missing role or warehouse back first, in a plan of its own.
   (c) It stays refused.

   Eldon's side: (a), a later version may bring the module back with a changed definition. Correctness. Not the cheap one.
4. **Unfinished documents (both; before `manufacturing`, or `projects` that bills hours, can be switched off on a site).**
   For example a work order in progress or hours not yet billed. (a) Switching off is blocked while there are any
   (`subject_in_use`). Recommended, for correctness of stock and ledger. (b) The module goes off and they wait untouched
   until it is on again. (c) They may be finished while the module is off.

   Eldon's side: (a), switching off is blocked while work orders or unbilled hours are open. Correctness of stock and
   ledger. Not the cheap one.

   Which work orders and hours count as open is in engine-adapter.md 5.6.6.

   With (a), a rollback of a switch-on is blocked in the same way, because it runs `plan` on a switch-off (engine-adapter.md
   5.6.6). The undo of a run that failed after it had switched the module on is another case, because a stopped undo leaves
   the site in `recovery_required`. Eldon's side, on the same general word, for correctness: the undo of a failed run runs to
   its end all the same, so the site returns to a known state; documents that people opened in between are kept, never
   deleted. The outcome counts them for each module in `keptDocuments`, and the adapter keeps in its own record which
   documents they are (engine-adapter.md 5.6.6; taken on the same general word,
   [comment 8239884025](https://github.com/EldonsLogic/Orrery/pull/1206#issuecomment-8239884025)). The partner's
   yes covers this point too (card 44); Eldon has not read it. The billing of `projects` has a rule of its own (Q-1038, card 74,
   ADR-0192 point 9).
5. **Settings an adapter does not write (both).** Q-961 option 1 lets an adapter answer `applied` for settings on its own
   list, shown in the plan. The plan has no place for that list yet. The text here keeps module settings, such as consent
   and tracking, off that list. (a) Keep it so. Recommended, for security. (b) Allow it for named settings once the plan
   shows the list.

   Eldon's side: (a), an adapter never answers `applied` for a module setting it did not write. Security. It is also the
   cheap one; the price is that a module waits until every setting is built.

## Supersedes
none (builds on ADR-0079 and ADR-0115)
