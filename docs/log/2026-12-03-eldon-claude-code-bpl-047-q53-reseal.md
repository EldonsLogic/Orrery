# Session log: bpl-047-q53-reseal

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-047

## Summary
BPL-047 part 2 (Q-53, Q-54): took the WIP `change_engine` adapter-id commit (632ab4a6), rebased it onto the #469 branch, re-sealed the three compiled-artifact samples and added Proposed ADR-0086 for Sam to accept. Eldon approved the re-seal of exactly these three sample files on 2026-12-03 (Cross-lane: not needed, no lane path touched beyond BPL-047's own).

## Files touched
- contracts/examples/compiled-artifact-{add-field,add-workflow-state,remove-field}.json: adapter id `change_engine`; Blueprint base/target hashes and diffHash regenerated; `contentHash` and `artifactId` re-sealed with `seal()` from services/blueprint/adapter/testkit.py (no hand edits, same formatting, 6 lines each plus the id lines).
- services/blueprint/tests/adapter/golden_export_hashes.json: regenerated with the test's own `sample_sequence_hashes` (export hashes depend on the Blueprint hash).
- docs/decisions/ADR-0086-*.md and INDEX.md: Proposed ADR for Q-54 (backward-only references) and Q-53.
- Plus the WIP commit: contracts/engine-adapter.md, contracts/examples/blueprint-trading-minimal.json, adapter fake/testkit, fixture registry, new test.

## Decisions
- ADR-0086 (Proposed). Method for the hashes: rebuilt the revision chain (rev 1, 2, 3) from the old example Blueprint, confirmed it reproduced every old hash and diffHash exactly, then rebuilt it from the new Blueprint with `bpdiff` and replaced old with new values.

## Tokens or cost
Unknown.

## Next step
Sam reviews and accepts ADR-0086; Eldon line-by-line (Tier 3, contracts). Contract text for the backward-only rule lands with the compiler (BPL-004). Note: this session ran on Sonnet, not Opus; the Tier 3 review should be Opus.
