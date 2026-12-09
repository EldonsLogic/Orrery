# Session log: fix-532-renumber-0-10-0

Date: 2026-12-08
Author: eldon
Tool and model: claude-code (Opus)
Plan IDs: BPL-081

## Summary
Renumbered #532's Blueprint change from 0.8.0 to 0.10.0, because #398 (BPL-055) holds 0.8.0 and carries #412 (BPL-066) at 0.9.0; merged origin/main into the branch (no rebase).

## Files touched
- contracts/blueprint.schema.json: `$id` and `version` 0.10.0
- contracts/README.md: Blueprint row 0.10.0
- contracts/blueprint-modules.md: Version 0.10.0; changelog line 0.10.0 notes it follows 0.9.0 (BPL-066) and 0.8.0 (BPL-055), whichever lands first keeps its number
- docs/decisions/ADR-0095-blueprint-0-10-0-isadmin-covers-memory-admin.md (renamed from `-0-8-0-`, Proposed, only on this PR): title, version, version-number note, pre/after 0.10.0
- docs/decisions/INDEX.md: ADR-0095 row
- contracts/tests/test_blueprint_isadmin.py: expected version and ADR path
- docs/PLAN.md: OPR-030 row version references

## Decisions
- Coordinator decision: #398 keeps 0.8.0 and 0.9.0 (older, #412 stacks on it); #532 takes 0.10.0. No new ADR (ADR-0095 is Proposed and edited in place).

## Tokens or cost
Unknown.

## Next step
Sam re-review of #532 (Tier 3); BPL-081 merge after line-by-line.
