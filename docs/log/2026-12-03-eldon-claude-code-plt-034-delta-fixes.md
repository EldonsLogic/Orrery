# Session log: plt-034-delta-fixes

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: PLT-034

## Summary
Fixed the four findings of the delta re-review of PR 473, tests first: approve applies before it spends the request; a founder must approve a new founder once one exists (first founder is the stated bootstrap exception) and the last founder cannot be un-founded; `workload_id` is under the audited-only repository guard; service token expiry is capped at the workload credential expiry.

## Files touched
- services/control-plane/identity/: service, repository, tokens
- services/control-plane/tests/identity/test_plt034.py: five new tests, one existing test now approves with a founder
- docs/decisions/ADR-0085-token-kind-and-session-id-claims.md: still Proposed, text matches code

## Decisions
- [ADR-0085](../decisions/ADR-0085-token-kind-and-session-id-claims.md) (Proposed; Accepted is for the founders).

## Tokens or cost
Unknown.

## Next step
Founders: accept ADR-0085 before merge (Tier 3). Gateway lane: unchanged asks in the ADR.
