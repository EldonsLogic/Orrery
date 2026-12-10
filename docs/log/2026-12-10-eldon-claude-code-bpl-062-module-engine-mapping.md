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

## Round 1 fixes (#691 review by the partner, CHANGES_REQUESTED at 1b48d387)
Tool and model: claude-code, Claude Opus 5.5 (claude-opus-5-5), one advisor call to Opus 5.5. The first round's exact Sonnet version was not recorded.
Brief (from the coordinator): read the partner's review on #691, fix the High and every other real defect it lists in the same PR with tests, change only the paths this PR touches plus what the High strictly needs in contracts/, stop on a lane or founder question, run the tests and repo checks, push once, comment the fixes with the new head.

- H1: the rigid check (`test_engine_mapping_modules.py`) now looks a row type up through its parent records, treats a child entry as a row of its parent's record, resolves `via` to a record or a row type, and fails closed on a record or row the list does not know; one failing case per route (engineField, engineRow, child entry, via to a row, via to an unknown record, unknown record, fieldTargets, fieldTargets as rows, fixedValues).
- M1: rule 8 is keyed on the engine record, not on `concepts`; it runs over every example, and the golden-path item (cost price on Item valuation_rate, selling price on Item Price) is the one pinned exception. Concept entries map exactly the listed records, over every example.
- M2: new rule 9 (an adapter-written setting reaches no rigid or unknown target), checked over every example, failing cases for a record, a row, an unknown record and an adapter-owned rigid field; `projects.timesheets` stated as not mapped yet.
- M3: the three record forms exclude each other in the schema; new refusal case.
- M4: submit and cancel of `subcontracting_receipt` with the human floor; rule 3 test runs over every example.
- L2 PLAN row text, L3 switch list derived from the Blueprint schema and setting names checked, L4 engineRow tied to engineRows, no engineRows on a platform record, activity type held once, L5 one value per site (Manufacturing Settings `issingle: 1` at erpnext v15.124.5, read 2026-12-10), L7 consent text.
- Left: M5 was a founders' decision (since decided, below); L6 is BPL-056's; L8 size, no split asked. The golden-path and purchasing examples are not in this PR, so the item conflict is pinned, not fixed.

## M5 decision
Eldon 2026-12-10 ("Yes, own opt-in only"), partner to confirm: the engine unsubscribe flag is cleared only by the contact's own later opt-in, never by a staff or tenant-recorded change. Written into engine-mapping.md, ADR-0121 and the schema (`platformToEngine: revoke_or_contact_opt_in`, `flagClearedBy: contact_opt_in`), with schema refusal tests.
