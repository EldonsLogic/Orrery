# Session log: plt-034-agent-run-tokens

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: PLT-034

## Summary
Built the identity side of agent run tokens (Q-150, ALP-001 to ALP-004) as a separate signed token type with an in-memory grant port, tests first; every verify re-reads the grant and the on-behalf-of membership and fails closed. Nothing routes to it, so no agent write tool is unblocked. Row stays `doing` (Tier 3).

## Files touched
- services/control-plane/identity/agent_tokens.py: new module (config, grant record and port, mint, verify)
- services/control-plane/tests/identity/test_agent_run_tokens.py: new tests (interchangeability, tenant isolation, claims, time, grant and membership live checks, store errors)
- services/control-plane/identity/errors.py: IDN-077, IDN-078
- services/control-plane/README.md: codes range and one sentence on run tokens
- services/control-plane/identity/models.py, services/control-plane/identity/tokens.py: comment-only wording (access tokens never carry AGENT)
- docs/decisions/ADR-0120-agent-run-tokens.md, docs/decisions/INDEX.md: Proposed ADR
- docs/open-questions.md: Q-852 (lifetime), Q-853 (who may mint), Q-854 (cache)

## Decisions
- Proposed ADR-0120 (needs both founders and a security review before acceptance).

## Tokens or cost
Unknown.

## Review round 1 (#664, Eldon's line-by-line comment)
Fixed the must-fix items: on-behalf-of read now strict (exact types, ids asked for, enum identity, `active is True`, odd rows IDN-078) and grant read uses `is not True` and an exact int version, tests first (15 new cases); exact codes in three loose asserts; verify docstring order; ADR-0120 spec section numbers (8, 14), grant expiry and kill switch ownership, finished-run residual, no delegated run tokens until ALP-038 and ALP-041. Findings 4, 6, 7, 8, 12, 13 stay owed before ADR acceptance or any route, as the review marks them.

## Review round 2 (#664, partner review at c4141866)
M1: new `osv` claim (on-behalf-of membership session version) compared on verify, so suspend/restore, remove/re-add and tenant suspend/reopen no longer revive a token (tests first). M2: mint takes `obo_session_version` and refuses a stale one, so re-minting after revoked sessions fails; residual wording corrected; Q-853 extended. M3: ADR-0120 item 6 now needs the gateway permission intersection (ALP-006) and states claims grant nothing. L1 signer error now IDN-003; L2 and L4 were already fixed in round 1; L3, L5, L6, L7 in ADR and docstrings.

## Next step
PLT-034: founder answers to Q-852 to Q-854, ADR-0120 security review and acceptance; then the mint caller check and the durable grant store. Gateway consumer is partner work (PLT-051 style row).
