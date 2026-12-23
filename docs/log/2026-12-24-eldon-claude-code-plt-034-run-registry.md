# Session log: plt-034-run-registry

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6 (worker subagent)
Plan IDs: PLT-034

## Summary
Closed the residual risk "for a run it started is not checked" from the 2026-12-17 log: `issue_run_token` now asks an injected run registry port, reads the run first and claims it as its last step. Only an in-memory fake implements the port; no runtime is wired and no route calls the mint.

## Files touched
- services/control-plane/identity/run_registry.py: new; `AgentRun`, `AgentRunPort` (`get_run`, `claim_mint`), `InMemoryAgentRuns`, the read and claim checks
- services/control-plane/identity/agent_tokens.py: `issue_run_token(identity, cfg, grants, runs, ...)`; a required argument, so no caller can skip the registry
- services/control-plane/identity/errors.py: IDN-079 (run unknown, ended or not started as asked); IDN-078 text also names the run
- services/control-plane/tests/identity/test_agent_run_registry.py: new, written first
- services/control-plane/tests/identity/test_agent_run_mint_caller.py: helpers start a run in the fake registry
- services/control-plane/README.md: what the real registry must guarantee

## Decisions
- None new; this builds Q-853. ADR-0120 stays Proposed. Defaults to confirm at its security review: longest run age for a mint 600 s (the scheduler's `MAX_RUN_S`), longest wait 2 s, and one mint at a time per run (the loser of a race reads again).

## Residual risks
- A token minted just before the end of its run verifies until it expires (at most 300 s): `verify_run_token` does not read the run.
- A compromised runtime workload that may write to the registry can still start a run and mint for it.
- With long ids the audit detail reaches its 200 character cap and the reason at its end is cut (the code stays); the fix belongs in `IdentityService.decision`, outside this slice.

## Tokens or cost
Unknown.

## Next step
PLT-034: ADR-0120 item 6 text (still says the registry does not exist) and its security review; a durable grant store and run registry (Q-151); verify reads the run state before any route.
