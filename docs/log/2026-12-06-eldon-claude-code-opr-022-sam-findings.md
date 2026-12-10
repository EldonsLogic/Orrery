# Session log: opr-022-sam-findings

Date: 2026-12-06
Author: eldon
Tool and model: claude-code
Plan IDs: OPR-022

## Summary
Sam's M1 and L2 on #472. M1: removed the `operator` role; `admin_reveal` and `allow_one_purge` refuse every call with `not_admin` (ADR-0091 items 3 and 11; `AdminClaims.role` stays until OPR-023); OPR-023 row names SEC-024 and GOV-065 and drops the operator override. L2: a cap halt and its grant clear only when no expired row is waiting, so a backward then forward reading no longer clears them (test first). Merged the base branch first.

## Files touched
- services/operate/memory/service.py, tests/test_memory.py: the two refusals, L2 fix, tests use a `_grant` helper
- docs/architecture/tenant-memory.md, docs/PLAN.md: wording and OPR-023 row

## Decisions
- Fail-closed choice for `allow_one_purge` (refuse until OPR-023) needs founder confirmation; ADR-0091 is still Proposed and its security review is owed.

## Tokens or cost
Unknown or approximate, if known.

## Next step
OPR-023 after ADR-0091 is Accepted.
