# Session log: bpl-047-review-changes

Date: 2026-12-03
Author: eldon
Tool and model: Claude Code / Sonnet 5.5
Plan IDs: BPL-047, BPL-070, BPL-071, BPL-072

## Summary
Applied Eldon's line-by-line review of PR 469 (10 requested changes, head 9f4261c): a migrated frozen Blueprint is reset to `draft`, `migrate()` checks the grant through a control-plane verifier, the tests are tightened, and the two new plan rows are renumbered.

## Files touched
- services/blueprint/migrate/core.py: `grant_verifier` hook (`MIG-STATE-003`), exact-type grant check, reset of `meta.buildState` to `draft`, `previous_build_state`
- services/blueprint/tests/migrate/test_migrate_control_plane_only.py, test_migrate.py: `False`, subclass grant, verifier, frozen no-op, repo-wide name scan
- services/blueprint/tests/build_state/test_bs_migrated_frozen.py: new; a build refuses the migrated revision (BS-008)
- services/blueprint/README.md, docs/architecture/blueprint-versioning.md: the rule in words; CLI flag removed from the README
- docs/PLAN.md: rows BPL-052 and BPL-053 renumbered to BPL-070 and BPL-071 (the old IDs belong to PR 395 and sibling branches; 070 and later were unused on origin); new row BPL-072 for the real verifier

## Decisions
- Security review of the operator grant: the line-by-line review by Eldon (human, 2026-12-03, PR 469 at 9f4261c). No separate model security review is recorded for this PR; these changes were written by Claude Sonnet 5.5 and still need a different model (Opus-class) to review them.
- No ADR for the operator grant: Q-87 is answered in GOV-075 and nothing under `contracts/` changes. The verifier is a real hook, so no "typed marker only" ADR is needed; the control plane's real implementation is BPL-072.
- Item 13 and 10: `meta` has `additionalProperties: false` and `contracts/` is not editable here, so the requirement is carried by resetting `buildState` to `draft`, which the build state machine already refuses to build (BS-008 on changed bytes, and no gate passes from `draft`).
- Q-141 exists in `docs/open-questions.md` (answered 2026-11-26).

## Tokens or cost
Unknown.

## Next step
BPL-072 once the control plane exists; BPL-047 second PR (Q-53, Q-54) with a Proposed ADR for Sam.
