# Session log: plt-034-identity-principal

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: PLT-034

## Summary
Identity now carries a verified principal kind (human or service; agent reserved and refused), a stable session id, staff links, a founder flag and staff lookup by verified channel. Tier 3: needs Eldon's line-by-line review.

## Files touched
- services/control-plane/identity/{models,tokens,service,repository,support,errors,__init__}.py: kind and sid claims, `issue_service_token`, `require_human`, `link_staff`, `set_founder`, channel lookups, IDN-070 and IDN-071
- services/control-plane/tests/identity/{test_plt034,test_tokens}.py: 505 control-plane tests pass
- docs/PLAN.md: PLT-034 set to doing

## Decisions
- No contract edit, so no ADR. Customer and staff tokens gain claims `kind` and `sid` (internal to identity).
- NOT done, left in the row: agent run tokens (third kind, agent id, grant id and version, on-behalf-of). `agent` is refused in every realm, so agent write tools stay blocked (Q-150). Needs an ADR (ALP-001 to ALP-004) first.
- Staff role store is injected (`staff_roles`); none configured means restricted staff changes are refused (Q-450).
- Gateway part for Sam: forward `kind` and `sid` from verified claims to audit records (Q-609, PLT-031) and read them in the tenant-claims route (Q-451).

## Tokens or cost
Unknown or approximate, if known.

## Next step
Agent run tokens (split row after an ADR); PLT-031 wiring is Sam's.
