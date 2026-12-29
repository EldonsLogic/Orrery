# Session log: bpl-033-contract-0-4-2

Date: 2026-12-29
Author: partner
Tool and model: claude-code / Claude Opus 5.5
Plan IDs: BPL-033
Cross-lane: approved by eldon only as far as his general word on Q-968 goes ("accept what needs accepting", Eldon's side 2026-12-24, not point by point, and he can still change it; the partner 2026-12-27, https://github.com/EldonsLogic/Orrery/pull/950#issuecomment-8120490804). Q-968 gives: the next contract version saying an adapter blocks what it cannot build in full and takes a case off only when it builds it, a short ADR, conformance case ADP-C-078, lists on a built-in type only as the reviewed mapping names them, and the contract's sample order corrected first. Every line that goes further than Q-968's words (the re-sealed samples and golden hashes among them) and the lock on older sites are open for a founder, listed in ADR-0180 under "Open for a founder". Eldon's own read of all of it is pending.

## Summary
Engine adapter contract 0.4.2 writes down Q-968: an adapter blocks with `unsupported_value_type` what it cannot build in
full, and on an entity mapped to a built-in engine record it accepts an inline list only when the reviewed engine
mapping names it and it points to that child entity (an adapter with no engine behind it may keep any other list in
its own record; one on an engine blocks it). ADP-C-078 and a Proposed decision record; the example Blueprint's sales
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
- Fix round 1 (review of PR #1164): section 5.4, ADP-C-078 and ADR-0180 give one rule (an adapter on an engine blocks
  an unnamed list; one with no engine may keep it in its own record, and its export lists it); ADP-C-078 says a green
  run proves nothing about a write on an engine; "reviewed" put back in 5.4; the old-site lock and the lines past
  Q-968 are listed in ADR-0180 as open for a founder. ADP-C-078 now also checks the exported `target` and `kind`.

## Tokens or cost
Unknown.

## Next step
BPL-033: the engine side (a built-in record type accepts a line list only when the mapping names it), on top of this.
