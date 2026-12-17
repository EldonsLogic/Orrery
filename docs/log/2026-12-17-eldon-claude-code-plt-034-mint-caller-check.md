# Session log: plt-034-mint-caller-check

Date: 2026-12-17
Author: eldon
Tool and model: claude-code (Opus 5.5, worker subagent)
Plan IDs: PLT-034

## Summary
Built the Q-853 mint caller check for agent run tokens (Proposed ADR-0120 item 6): `issue_run_token` now takes the caller's raw staff service token, verifies it on every mint and mints only for the configured agent runtime account; no account configured means no one mints. The unchecked signer is internal (`_sign_run_token`). Still no route calls the mint.

## Files touched
- services/control-plane/identity/agent_tokens.py: caller-checked `issue_run_token(identity, cfg, grants, caller_token=...)`, `AgentRunConfig.runtime_staff_id` (default empty), audit action `agent_run.issue`, identity service clock
- services/control-plane/tests/identity/test_agent_run_mint_caller.py: new, 15 tests (written first, failed before the build)
- services/control-plane/tests/identity/test_agent_run_tokens.py: helpers call `_sign_run_token`
- docs/decisions/ADR-0120-agent-run-tokens.md: item 6 notes Q-853 is built (ADR stays Proposed)

## Delegated tasks
- Worker subagent (this session): slice chosen from what is left on origin/main after #473 and #664; result: PR opened.

## Decisions
- None new. Q-853 was answered by Eldon on 2026-12-10; this builds that answer. ADR-0120 stays Proposed until both founders accept it and its security review is done.

## Residual risks
- "For a run it started" is not checked: there is no run registry yet; any run id from the runtime account is accepted.
- The runtime account is one configured id; a compromised runtime workload can mint for any active grant and member in any tenant (bounded by grant and session-version checks).

## Tokens or cost
Unknown.

## Next step
PLT-034: ADR-0120 security review and acceptance; durable grant store (Q-151); run registry for the "run it started" check. Gateway consumer is partner work (PLT-051 style).

## Review fixes (Sonnet review of PR #794)
- Medium: the `agent_run.issue` audit detail now carries grant id and version, the on-behalf-of person, the thread and the expiry besides agent and run (ids only, no tokens). Tests assert each field.
- Low: added a test where a run token passed as `caller_token` is refused.
- Control-plane tests: 1563 passed.
