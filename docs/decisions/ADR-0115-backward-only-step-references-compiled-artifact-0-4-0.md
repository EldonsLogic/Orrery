# ADR-0115: Backward-only step references in compiled artifact and adapter contract 0.4.0

Status: Proposed
Owner: eldon
Approved by: pending (partner to review; carries out decision 1 of [ADR-0086](ADR-0086-backward-only-step-references-and-canonical-adapter-id.md), Proposed, which answers Q-54)

## Context
Q-54 asked whether the engine adapter must resolve forward references between compiled steps. Eldon answered on 2026-11-26 (safest option, partner to confirm): no new resolution duty for the adapter. The compiler orders steps so every reference points backward and splits any cycle into a create step and a later link step. The adapter keeps refusing, fail closed, any step whose reference does not exist when it runs, and the contract states both rules. ADR-0086 records that answer but leaves the mechanism and the contract text open. This ADR supplies them (BPL-047).

At compiled-artifact 0.3.0 ([ADR-0106](ADR-0106-compiled-artifact-certification-binding.md), merged in #598), the golden Blueprint's initial build has 15 steps with forward references, in four classes:
- an entity names its workflow (phase 4 to 8), and the workflow names the entity back, so this is a true cycle;
- a workflow transition names an approval (phase 8 to 9), and the approval never names the workflow, so this one is order only;
- a relation or a Link into a built-in entity points to a later entity of the same phase;
- a location names a parent that sorts after it.

The plan view does not see one more: the compliance `eInvoicing` setting (phase 1) names its component (phase 2). A role's `homeView` names reports and workflow transitions, but no adapter persists `homeView` (5.1), so it never reaches a step.

Phase numbers are fixed per step kind by the schema, so the first two classes cannot be fixed without a new artifact schema version. The fake adapter and the engine adapter speak 0.1 to 0.3 only, so the new order must be opt-in per adapter.

## Decision
1. **New version 0.4.0.** Compiled-artifact schema and engine-adapter contract 0.4.0 are 0.3.0 (bound components) plus backward-only references. The compiler emits 0.4.0, for the forward artifact and its inverse, only when the target adapter lists artifact schema `0.4.0`. Otherwise output is byte-identical to before. Version pairing (4.3) extends to the fourth pair.
2. **Rule.** In a 0.4.0 artifact, every Blueprint element a step names is created by an earlier step of the same artifact, or by no step of it (it already exists on the site, or it is an entity in `engine-builtin-entities.json` whose engine type exists before any step). The compiler checks this on both sides and refuses an artifact that breaks it (`CMP-ART-009`), so it never emits one.
3. **Create then link.** In 0.4.0, `entity.add` carries no `workflow` and no `relations`:
   - Each relation becomes a phase 5 `relation.add`. Adapters already did not create inline relations on `entity.add` (9.4 item 4).
   - The workflow becomes an `entity.set_property` with property `/workflow` in a new link phase 10, after the phase 9 `workflow.upsert`.
   - Both repeat the `entity.add`'s `sourceOps`, an extension of the ADR-0075 exactly-once exception.
   - A Link cycle among new entities is split as in ADR-0075, now also in an inverse that restores quarantined entities. An adapter that lists 0.4.0 therefore must state `features.splitLinkCycles` and owes everything it means (5.3, 5.6.3, ADP-C-073). The compiler never assumes the feature: a 0.4.0 compile for an adapter that does not state it is refused (`CMP-ART-007`).
4. **Phases for 0.4.0** (`$defs.phasesV2`):
   1. `settings.set`
   2. `component.enable`, `component.configure`
   3. `location.upsert`, parent first
   4. `entity.add`, with a Link or relation into a built-in entity as a soft edge
   5. `*.add`
   6. `*.set_property` except `entity.set_property /workflow`, and the reorders
   7. `role.upsert`
   8. `approval.upsert`
   9. `workflow.upsert`
   10. `entity.set_property /workflow` (the link), and the compliance `settings.set` of `/eInvoicing`, which names its component
   11. `report.upsert`
   12. `report.disable`
   13. `workflow.disable`
   14. `approval.disable`
   15. `role.disable`
   16. binding disable and child quarantines
   17. `entity.quarantine`
   18. `location.disable`
   19. `component.disable`

   Removals mirror the additions for workflows and approvals: a kept entity is unlinked before its workflow is disabled, and a workflow is disabled before the approvals it names. Location disables (phase 18) stay in pointer order, not children first, as in 0.3.0: no adapter persists `parent` today. A quarantined entity (phase 17) keeps naming a workflow disabled at phase 13. Both stay stored, since removal is quarantine or disable, never deletion. In 0.4.0, every `entity.set_property /workflow` sits in phase 10, including an incremental change of an existing entity's workflow. 0.1.0 to 0.3.0 keep their table (`$defs.phasesV1`).
5. **Adapter duty (contract 9.4, ADP-C-077).** An adapter that lists 0.4.0:
   - plans and applies each step against the site as the earlier steps leave it;
   - restores a retained entity whose definition equals the `entity.add` definition plus the steps detached from it, keeping retained relations and a retained workflow link inactive until their own steps run (contract 5.6.4);
   - gives `blocked` with `subject_missing` for a step whose named element does not exist when it runs, but never for a Link or relation into a built-in entity, even when a later step adds that entity.

   It resolves nothing forward.

## Alternatives rejected
- Adapter resolves forward references: rejected by Q-54 and ADR-0086 (a step's outcome would depend on later steps).
- Change the phases of 0.1.0 to 0.3.0 in place: adapters that pin those versions would receive an order they do not expect.
- Fold this into 0.3.0 before #598 merges: production artifacts are always 0.3.0, so the fake and the engine adapter would get the new phases before they implement them.
- Make built-in Link targets hard edges: they would create cycles that need splitting with no need, because the engine type exists before any step (Q-722).

## Consequences
- 0.4.0 is a breaking minor bump (contracts README rule 1: while the major is 0, a minor bump may break). The compiled-artifact schema `$id` moves to `compiled-artifact:0.4.0`, so a consumer that resolves the 0.3.0 id must move with it (two adapter tests did); 0.1.0 to 0.3.0 artifacts still validate against the new schema with their own phase table.
- Known limit: a location parent cycle passes the Blueprint validator and compiles at 0.3.0, but is refused at 0.4.0 (`CMP-ART-009`), and so is a change that removes both locations of such a cycle (its inverse cannot be ordered). No adapter persists `parent` today. Refusing the cycle in the Blueprint validator (outside this PR's paths) would make both versions agree; until then the refusal fails closed.
- With 0.4.0 the golden initial build has no forward reference, by the plan view (15 rows at 0.3.0, none at 0.4.0) and by the compiler's fuller check, which also covers the e-invoicing setting. Default compiles, the golden artifact, the snapshots and the 0.3.0 samples do not change.
- The plan view still counts a later step at the same pointer as a forward reference. For a change, that includes a 0.4.0 workflow link on an entity that already exists, which is a modification, not a creation. The compiler's own check (`compiler/backward.py`) uses creation.
- Nothing applies a 0.4.0 artifact yet. The fake adapter (BPL lane) and the engine adapter (ERP lane, partner) must each list 0.4.0, carry out section 5 of this ADR and pass ADP-C-077 before a caller sends 0.4.0. Until then, Q-54 holds on the compiler side only.
- 0.4.0 has more steps than 0.3.0 for the same Blueprint (the golden build: 85 at 0.3.0, 99 at 0.4.0), so a Blueprint near the 500-step limit can compile at 0.3.0 and be refused at 0.4.0 (`CMP-ART-003`). This fails closed.
- The reference classes are listed in contract 9.4 item 7. A role's `homeView` and a field's `visibleToRoles` name other elements but are not references, because no adapter persists them; an adapter may persist such a property only after a contract version adds it to the list.
- Open for the partner: whether enabling the e-invoicing component reads `mode` or `environment` at enable time (UNVERIFIED; they are now set after it, in phase 10). If it does, only `componentId` should move to phase 10.
- A relation of a new entity becomes an explicit `relation.add` step instead of an inline definition, which an adapter does not create on `entity.add` (9.4 item 4). Whether any adapter creates inline relations some other way today is UNVERIFIED.

## Supersedes
none (carries out ADR-0086 decision 1; ADR-0086 stays Proposed for its adapter-id decision)
