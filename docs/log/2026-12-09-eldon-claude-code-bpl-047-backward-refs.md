# Session log: bpl-047-backward-refs

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5 (subagent of the coordinator); advisor: the session's advisor tool, configured model Fable (ADR-0031 item 4)
Plan IDs: BPL-047

## Summary
Q-54 (backward-only step references with create-then-link) for BPL-047, compiler and contract side, under ADR-0115 (Proposed), stacked on #598 (BPL-086, compiled artifact 0.3.0). New compiled-artifact and adapter contract 0.4.0, emitted only for an adapter that lists it; default output byte-identical. Tests written first against the golden plan view (15 rows with forward references at 0.3.0, none at 0.4.0). Review before handback (advisor) found a reference the plan view does not list: the compliance `eInvoicing` setting names its component; it is now in the link phase and in the compiler check. Role `homeView` references are out of scope (no adapter persists `homeView`).

## Files touched
- services/blueprint/compiler/backward.py (new): detach relations and workflow from entity.add, 0.4.0 phases, locations parent first, the invariant check (CMP-ART-009).
- services/blueprint/compiler/core.py, steps.py, incremental.py, artifact.py, __init__.py: 0.4.0 path behind `artifact_schemas`.
- contracts/compiled-artifact.schema.json (0.4.0, `$defs.phasesV1` and `phasesV2`), contracts/engine-adapter/{plan,preview,apply,rollback}.schema.json ($ref), contracts/engine-adapter.md (0.4.0: 4.3, 9.3, 9.4 item 7, ADP-C-077, changes), contracts/README.md.
- services/blueprint/tests/compiler/test_cmp_backward_refs.py (new); test_cmp_link_order.py and test_cmp_step_uniqueness.py (monkeypatch signatures).
- services/blueprint/tests/adapter/test_adp_binding.py, test_fake_selfcheck.py: the schema `$id` constant only (outside the brief's listed paths; needed because the `$id` moves to 0.4.0).
- services/blueprint/tests/adapter/test_adp_canonical_adapter_id.py: one line so the sample scan accepts an initial build with no inverse (outside the brief's listed paths, same lane; needed for the 0.4.0 initial-build sample).
- contracts/engine-adapter/capabilities.schema.json, contracts/examples/compiled-artifact-v0-4-*.json (partner review).
- docs/decisions/ADR-0115-backward-only-step-references-compiled-artifact-0-4-0.md, docs/decisions/INDEX.md.

## Decisions
- ADR-0115 (Proposed): 0.4.0 instead of changing 0.1.0 to 0.3.0 in place; a reference to a built-in entity counts as existing; inverse restore cycles are split in 0.4.0.

## Review round 1 (line-by-line by Eldon on #647, head ef30ffd2)
- Item 1 (blocking): the compiler no longer switches `splitLinkCycles` on; an adapter that lists 0.4.0 without stating it is refused (CMP-ART-007); 4.3 and 5.1 say it MUST state it; ADP-C-073 covers it and the inverse restore split.
- Items 2, 3, 6, 7: built-in exemption, the reference classes and both exclusions listed in 9.4 item 7 and the schema rule; 0.4.0 phase numbers and the location exception in the sort rules; 0.4.0 in the emitted-version text; ADP-C-077 after 076.
- Item 4: `phasesV2` refuses `entity.add` with a workflow or non-empty relations (negative tests).
- Items 8, 9, 12: ADR-0115 says location disables stay in pointer order and notes the step count; tests for the built-in case, a location parent cycle, an e-invoicing change below the property and a repeat compile. Item 5 is in ADR-0115 as an open question for the partner.

## Review round 2 (delta review on #647, head a3bdfd94)
- Item 1: `field.set_property` and `relation.set_property` `/target`, and `binding.set_property` `/component`, are step references (contract 9.4 item 7 and `step_references`); test for a retarget to an added entity.
- Item 2: `phasesV2` requires `relations` to be an array; cases for an object, a string and null.
- Item 3: ADP-C-077 checks that capabilities listing 0.4.0 state `features.splitLinkCycles`. Item 4: PR body counts updated (27 tests in the file).

## Partner review (sayegh9 approval at c9e8dba9, 2 Medium, 6 Low)
- M1: `capabilities.schema.json` lists `features.splitLinkCycles` (optional boolean) and requires it true when `artifactSchemaVersions` lists 0.4.0; 5.1 updated; tests.
- M2: new contract 5.6.4 (detached `relation.add` and `/workflow` link: compensation, restorable partial definitions, re-activation instead of `subject_exists`); ADP-C-077 adds rollback then re-apply and quarantine then re-add.
- L1, L4: ADR-0115 records the location parent cycle limit and the breaking minor bump. L2: "exactly" dropped; validator-only references named as ordered by phase; relation soft-edge wording fixed. L3: two 0.4.0 samples (initial build, change with inverse) and a test. L5, L6: PR title and body updated (no longer stacked; ADR-0031 line-by-line record), ADR-0115 says #598 is merged, this log names the advisor.

## Tokens or cost
Unknown.

## Next step
- Fake adapter (BPL lane) and engine adapter (ERP lane, partner) list 0.4.0, carry out ADR-0115 item 5 and pass ADP-C-077; until then nothing applies a 0.4.0 artifact. Partner review of ADR-0115 before merge.
