# ADR-0187: Module steps in compiled artifact and adapter contract 0.5.0

Status: Proposed
Owner: eldon
Approved by: pending. No founder has read or accepted this text. Both have said only that compiling modules into files
may be built now: Eldon by button on 2026-12-30, "Yes, files only (Recommended)"
([comment 8230154294](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8230154294)), and the partner on
2026-12-30 19:02Z, "A", files only, "Your agent can start."
([comment 8231591221](https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8231591221)). Tier 3 (`/contracts`,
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
4. **Storage review.** On and change always count as adding storage, off never. The person at the storage gate therefore
   sees every module change, also one that only renames a label.
5. **What cannot be undone exactly.** A swapped component, a concept bound to another entity or unbound, a stage whose
   kind changes, a task status whose engine status changes: `reversible: false`, so automatic rollback refuses it.
   Switching a module off, or dropping a stage, status, source or reason, keeps the data and can be undone.
6. **Ledger, stock and tax.** Nodes are copied word for word and no figure is computed. `touchesLedgerOrTax`, and with it
   team review, is set for every step on `manufacturing` or an entity it binds, for `projects` that bills hours, and for
   a module with a ledger or tax component on it or on one of its entities. For `manufacturing` the schema refuses an
   artifact without the two flags: the Blueprint diff alone does not ask for team review when it is switched off.
7. **Export.** `modules` joins `export_config` as an object by module key, left out when no module is on, so the export
   of every site without modules keeps its bytes.

The exact text is in [engine-adapter.md](../../contracts/engine-adapter.md) 4.3, 5.1, 5.6, 5.8, 9.3 to 9.5, 9.7 and
ADP-C-079, and in [compiled-artifact.schema.json](../../contracts/compiled-artifact.schema.json).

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

## Consequences
- 0.5.0 is a breaking minor bump (contracts README rule 1). The schema `$id` moves to `compiled-artifact:0.5.0`; the two
  adapter tests that named the old id moved with it. Artifacts 0.1.0 to 0.4.0 stay valid, and an adapter that lists none
  of this answers `capabilities` as before.
- Files only. No adapter lists 0.5.0, so nothing here can be applied to a customer's system. The engine adapter lists
  0.3.0 at most; the partner's side has to take up 0.4.0 and then 0.5.0 before a customer uses a module.
- A change stores the module node four times, undo included. The largest example module is 3.6 KB; the 1 MiB limit
  refuses with `CMP-ART-003`.
- A module that was switched off comes back as it was; switched on again with other settings it is refused
  (`definition_conflict`). The owner switches it on first and changes it in a next plan. This is the existing restore
  rule (5.6).
- While an artifact that switches `crm` and `marketing` off runs, `marketing` is on for one step after `crm` is off.

## Open
1. **One mapping for two revisions (BPL-061, next change).** The compiler holds one engine mapping against the base and
   the target. `CMP-MAP-010` wants its concepts to equal the binding of both, so switching a module on or off in a live
   plan, or rebinding a concept, is refused before any step is made. `test_cmp_module_samples.py` pins this. Suggested:
   the compile takes the base revision's own mapping beside the target's, and each revision is checked with its own, so
   that no check gets looser.
2. **Concept of a new entity (partner, real adapter).** An adapter picks the engine record by concept, but `entity.add`
   (phase 4) does not carry it and the module step comes later (phase 11). The adapter has to read it from the engine
   mapping, or a later contract version puts it on the entity step. It does not matter while only files are made.

## Supersedes
none (builds on ADR-0079 and ADR-0115)
