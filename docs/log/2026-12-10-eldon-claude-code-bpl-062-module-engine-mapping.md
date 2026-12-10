# Session log: bpl-062-module-engine-mapping

Date: 2026-12-10
Author: eldon
Tool and model: claude-code (Claude Sonnet; one advisor call to a stronger model)
Plan IDs: BPL-062

## Summary
Engine-mapping contract 0.3.0 adds module concepts (ADR-0121, Proposed). The row stays doing: the compiler check it names is outside this task's allowed paths.

## Files touched
- contracts/engine-mapping.schema.json, engine-mapping.md: concepts, several or no engine record, rows, module settings, marketing audience and consent, rigid-field rule 8; 0.3.0
- contracts/examples/engine-mapping-modules.json: new example over blueprint-modules-minimal.json
- contracts/README.md: version row
- services/blueprint/tests/test_engine_mapping.py: each example is checked against its own fixture Blueprint
- services/blueprint/tests/test_engine_mapping_modules.py: new
- docs/decisions/ADR-0121-engine-mapping-for-module-concepts.md, INDEX.md
- docs/PLAN.md: BPL-062 blocked to doing

## Delegated tasks
- None.

## Found
- engine-mapping-golden-path.json (and the evals interview-template mapping) map item `cost_price` onto the rigid Item `valuation_rate`; not changed here, must change before item is bound to `manufacturing.item`.

## Decisions
- [ADR-0121](../decisions/ADR-0121-engine-mapping-for-module-concepts.md), Proposed.
- Unblocked on: both founders' signatures in docs/product/capability-matrix.md section 9 (2026-12-09); CRM, projects and manufacturing cells commit, marketing proof pending. Contract only, no engine write, so M1's exit is not needed.

## Tokens or cost
Unknown.

## Next step
BPL-062: make `services/blueprint/compiler/mapping.py` refuse rigid targets (engine-mapping.md rule 8) and concepts that differ from the Blueprint's binding. BPL-061: add the concept property to the compiled artifact (after #647). Tier 3 review of this PR.
