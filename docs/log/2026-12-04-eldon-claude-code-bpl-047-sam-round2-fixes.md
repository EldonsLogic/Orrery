# Session log: bpl-047-sam-round2-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-047

## Summary
Fixes for the partner's round-2 findings on PR 469 (Tier 3, operator grant). One shared grant check used at construction and in `migrate()`; the grant is bound to a Blueprint id, revision and target version; a frozen revision outside the known pre-live states is refused.

## Files touched
- services/blueprint/migrate/core.py: `_grant_problem` (exact str, non-blank, no control characters, step_up True, integer revision), grant binding fields, `PRE_LIVE_FROZEN` allowlist with MIG-STATE-005
- services/blueprint/tests/migrate/test_migrate_control_plane_only.py, test_migrate.py, tests/build_state/test_bs_migrated_frozen.py: new checks and the new grant signature
- services/blueprint/README.md, docs/architecture/blueprint-versioning.md, docs/PLAN.md (BPL-072 row: tenant binding)

## Decisions
- None needing an ADR. The grant signature changed (three new required fields); no caller exists outside tests (the repo-wide scan keeps it so). Tenant binding stays with BPL-072.

## Tokens or cost
Unknown.

## Next step
Different-model Tier 3 review of the new head; Eldon line-by-line of the changed lines; BPL-072.
