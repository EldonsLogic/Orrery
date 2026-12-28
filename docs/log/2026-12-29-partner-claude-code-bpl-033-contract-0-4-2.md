# Session log: bpl-033-contract-0-4-2

Date: 2026-12-29
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: BPL-033
Cross-lane: approved by eldon (Q-968 in docs/open-questions.md, answered on both sides: Eldon's side 2026-12-24 on his general word "accept what needs accepting", not point by point, and he can still change it; the partner 2026-12-27, https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8120490804. Q-968 gives: the next contract version saying an adapter blocks what it cannot build in full and takes a case off only when it builds it, a short ADR, conformance case ADP-C-078, lists on a built-in type only as the reviewed mapping names them, and the contract's sample order corrected first. Not named in Q-968: the six resealed contracts/examples/compiled-artifact-*.json and services/blueprint/tests/adapter/golden_export_hashes.json; they follow from the corrected sample (new hashes only). Eldon's own read of all of it is pending.)

## Summary
Engine adapter contract 0.4.2 writes down Q-968: an adapter blocks with `unsupported_value_type` what it cannot build in
full, and on an entity mapped to a built-in engine record it accepts an inline relation only when the engine mapping
names it and it points to that child entity. ADP-C-078 and a Proposed decision record; the example Blueprint's sales
order list now points to a new `sales_order_line` child entity, as the golden-path mapping names it.

## Files touched
- contracts/engine-adapter.md: 0.4.2 (5.4 "What an adapter blocks", ADP-C-078, changes entry); contracts/README.md: index row.
- contracts/examples/blueprint-trading-minimal.json: the sales order list points to a new minimal `sales_order_line` child entity.
- contracts/examples/compiled-artifact-{add-field,add-workflow-state,remove-field,v0-3-add-field,v0-3-add-workflow-state,v0-3-remove-field}.json: new revision and diff hashes, sealed again (hashes only).
- services/blueprint/tests/adapter/golden_export_hashes.json: the fake's export hashes of the corrected example.
- services/blueprint/tests/adapter/test_adp_unbuilt.py: ADP-C-078.
- docs/decisions/ADR-0180-adapter-blocks-what-it-cannot-build.md: Proposed, approved by nobody yet; docs/decisions/INDEX.md: its row.

## Decisions
- Q-968 written down as ADR-0180 (Proposed), for Eldon's line-by-line read. Section 5.4 speaks of lists, as Q-968 does; a single reference falls under the first sentence (blocked unless built in full).

## Tokens or cost
Unknown.

## Next step
BPL-033: the engine side (a built-in record type accepts a line list only when the mapping names it), on top of this.
