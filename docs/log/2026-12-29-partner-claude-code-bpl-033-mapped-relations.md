# Session log: bpl-033-mapped-relations

Date: 2026-12-29
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: BPL-033
Cross-lane: none (apps/engine/ is the partner's lane; .github/ and docs/log/ are shared)

## Summary
The real engine adapter no longer answers "applied" for an inline relation on a built-in (mapped) record type unless the
reviewed mapping names that list and it points to that child entity; every other list (Q-968 point 2) and an inline
single reference (point 1) is refused before any write, at plan, readiness and execute. Needs the contract part (engine adapter contract 0.4.2 and the corrected
example Blueprint) merged first.

## Files touched
- apps/engine/change_engine/change_engine/adapter/mapping.py: `CONTRACT_CHILD_LISTS` (the six lists of the mapping files) and `mapped_child_list`.
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: `unbuilt_definition_reason` refuses other inline relations on a mapped type, and `entity.quarantine` of a mapped type whose record holds one (its undo would be refused); one exception read on the engine (`_held_references_only`): a single reference `relation.add` wrote, held now as a visible Link this adapter placed, lets the removal (plan: `unbuilt_reason` and `default_refusals`) and its undo (`_refuse_unbuilt`) through; the `inline_relations` sentence.
- apps/engine/change_engine/change_engine/adapter/README.md: "Lists on built-in types" and the listed-settings line.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_mapped_relations.py: new (written first, red without the change).
- apps/engine/change_engine/change_engine/tests/test_bpl_033_nothing_ignored.py, test_bpl_027_fixture_real_adapter.py: price_list now refused in the raw fixture and dropped from the bench fixture; an inline reference on a mapped type built only on an older site; on the bench, the six line lists read (test_05) and a live removal and rollback of price_list holding a reference (test_22, `held_reference_removal`).
- .github/workflows/tests.yml: the new test file in the BPL-033 job.

## Decisions
- Choices where Q-968 leaves room, all on the refusing side, are for the coordinator: kind and cardinality required,
  exact names, and no removal of a mapped type whose record holds any other list.
- Fix round: a mapped type whose record holds a single reference that `relation.add` really wrote is removed,
  undone, rolled back and restored again as before this change; the plan, readiness and execute read the engine for
  it. Still refused at plan: a step whose definition leaves out a reference the record holds, a reference the engine
  does not hold as this adapter placed it (an older site's inline one, a field made by hand, hidden or of another
  target), and the reference and its type removed in one plan (two plans work). Today's compiler emits neither of the
  last two for a type's removal (measured on the trading fixture). The contract part is ADR-0180.
- Fix round 1 (review of PR #1165): the refusal of an inline single reference is put on Q-968 point 1 and the first
  sentence of contract 5.4 (README, mapping.py, comments); the claim that a 0.4.0 artifact emits the two refused cases
  is dropped (not shown); a person deleting the Link during a run is kept at recovery_required, written in the README
  and pinned by a test; each guard of `_split_references` (delete rule, ids once) has a test that turns red without it;
  the bench now reads the six line lists (test_05) and removes and rolls back a mapped type holding a reference
  (test_22), first run in CI. The lock on older sites is an open founder question in ADR-0180; no way out is built.

## Tokens or cost
Unknown.

## Next step
BPL-033: Eldon's line-by-line read (Tier 3, RULES 42 security review); a real-bench run of the adapted fixture (BPL-042).
