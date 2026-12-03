# Session log: bpl-047-round-3

Date: 2026-12-03
Author: eldon
Tool and model: Claude Code / Sonnet 5.5
Plan IDs: BPL-047, BPL-072

## Summary
Applied the delta re-review of PR 469 (head 1f99ddf4): the grant verifier is stated plainly as a caller-supplied hook and not a security boundary until BPL-072; the verifier now runs after the steps and result check; a `live` Blueprint is refused; the digest question is answered and tested.

## Files touched
- services/blueprint/migrate/core.py: verifier moved last; `MIG-STATE-004` for `live`; docstring says the verifier is not a security boundary
- services/blueprint/tests/migrate/test_migrate_control_plane_only.py: failed migration does not use the grant; `live` refused
- services/blueprint/tests/build_state/test_bs_migrated_frozen.py: a step that changes only meta still needs a new approval
- services/blueprint/README.md, docs/architecture/blueprint-versioning.md, docs/PLAN.md (BPL-072 acceptance lines)

## Decisions
- The approval digest is a hash of the whole document including `meta` (`build_state/canon.py`), so a meta-only change cannot keep an approval; no migrate-side guard is needed, a test now pins it. The migration also always changes `schemaVersion` and `buildState`.
- `live` is refused (`MIG-STATE-004`) rather than reset to draft: no stricter grant exists, and demoting a running Blueprint silently is worse than refusing.
- Burn on attempt is avoided by running the verifier last; atomic consume after save stays with BPL-072.
- The store gets no record from `migrate()` (it is pure); BPL-072 carries the line that the control plane appends one.
- Still needs an Opus-class review (different model from the author).

## Tokens or cost
Unknown.

## Next step
BPL-072 once the control plane exists.
