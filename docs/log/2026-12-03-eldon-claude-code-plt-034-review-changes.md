# Session log: plt-034-review-changes

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: PLT-034

## Summary
Applied the 13 requested changes from Eldon's line-by-line review of PR 473: sub-reasons and plain gateway text, repository guards for kind and founder, workload verification, human and service verify split, dual control for link, unlink and founder changes, channel-lookup code and audit, required session id, and the missing tests.

## Files touched
- services/control-plane/identity/: errors, models, repository, service, tokens, __init__
- services/control-plane/tests/identity/test_plt034.py: tests first for every code item
- docs/decisions/ADR-0085-token-kind-and-session-id-claims.md and INDEX.md: Proposed ADR

## Decisions
- [ADR-0085](../decisions/ADR-0085-token-kind-and-session-id-claims.md) (Proposed).

## Tokens or cost
Unknown.

## Next step
Gateway lane (partner): use verify_staff_human_token and verify_service_token, show public_text, approval screen and founder notices (see ADR-0085 consequences).
