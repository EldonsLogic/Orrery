# Session log: bpl-071-integration-platform-kinds

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-071

## Summary
Eldon decided on 2026-12-04 that PR #505 (not #464) adds the `integration` and `platform` gap kinds that DSC-020 (#464) emits. The strict kind checks now accept them, with no wildcard; any other kind, including case variants, is still refused.

## Files touched
- services/blueprint/component_request/pipeline.py (+ README): both kinds accepted; configurable, never drafted by a model (parked as `unclassified` for a human, like `component` and `workflow`).
- services/discovery/quote/generate.py: both kinds in `KINDS`, priced like configurable requests (statutory kinds stay rigid-only).
- services/discovery/owner_approval/sections.py, labels.json (+ README): both kinds in `GAP_KINDS`, with English and Arabic labels.
- Tests: new accept test per kind in the three BPL-071 kind test files; unknown-kind tests now use `Integration`, `PLATFORM` and empty kinds, so they still prove fail-closed refusal. The cross-module kind-set agreement test still passes.

## Decisions
- `integration` and `platform` are not rigid-zone: #464 emits them as `configurable`.
- Not named as a kind of #464: `compliance` stays as before.

## Tests
pytest: component_request, build_state, owner_approval, quote, gap_analysis and evals e2e rehearsal: 1028 passed.

## Tokens or cost
Unknown.

## Next step
Round-2 review of #505, then Eldon's line-by-line (Tier 3). #464 can drop its kind workaround after #505 merges.
