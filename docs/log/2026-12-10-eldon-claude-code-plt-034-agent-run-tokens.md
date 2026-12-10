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
- docs/decisions/ADR-0120-agent-run-tokens.md, docs/decisions/INDEX.md: Proposed ADR
- docs/open-questions.md: Q-852 (lifetime), Q-853 (who may mint), Q-854 (cache)

## Decisions
- Proposed ADR-0120 (needs both founders and a security review before acceptance).

## Tokens or cost
Unknown.

## Next step
PLT-034: founder answers to Q-852 to Q-854, ADR-0120 security review and acceptance; then the mint caller check and the durable grant store. Gateway consumer is partner work (PLT-051 style row).
