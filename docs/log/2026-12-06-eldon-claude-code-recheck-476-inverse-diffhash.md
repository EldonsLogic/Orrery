# Session log: recheck-476-inverse-diffhash

Date: 2026-12-06
Author: eldon
Tool and model: claude-code, Sonnet 5.5
Plan IDs: BPL-047, BPL-070

## Summary
Independent re-check of the partner's round-1 finding 2 on #476 (inverse `diffHash` stale in the three compiled-artifact samples). Confirmed it with a test that rebuilds revisions 1 to 3 from the example Blueprint and recomputes every Blueprint hash and both `diffHash` values; it failed for all three samples. Regenerated the three inverse `diffHash` values (and the dependent seals and ids) with the repo's `seal()`, by text replacement so no other line changed. Cross-lane: none (all paths are Eldon's lane; `scripts/check_lanes.py --base` passes).

## Files touched
- services/blueprint/tests/adapter/test_adp_canonical_adapter_id.py: chain-rebuild test for hashes and both diffHash values
- contracts/examples/compiled-artifact-{add-field,add-workflow-state,remove-field}.json: inverse diffHash, inverse and outer contentHash and artifactId (5 values per file)

## Decisions
- None. The PLAN row BPL-070 (same fix) is left for the founders to mark done.

## Tokens or cost
Unknown.

## Next step
Founders decide the open round-1 items 3 (fake adapter still refuses `frappe`) and 5 (ADR-0086 drop-condition wording). BPL-070: mark done once this merges.
