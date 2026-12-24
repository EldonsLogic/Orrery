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

## Fix round after the security review (2026-12-24)
Security review of db29fe0a by claude-sonnet-5-6: three Medium and four Low findings, no way found to get a token without a matching running run. Fixed by claude-opus-5-6 (worker subagent), tests first. This section replaces the third residual risk, the 2 s default and the next step above.

- Finding 1: `IdentityService.decision` writes the reason first, so the 200 character cap of the audit cuts ids and never the reason.
- Finding 2: tests for a registry that answers with another run of the same tenant, and for a run that ends while its token is built (the claim must come after the signing).
- Finding 3: ADR-0120 (still Proposed) item 6 says what the run check does and that a durable registry is owed before any route.
- Finding 4: `read_running` returns only the version that was read, and `claim` takes tenant, run id and version, so a row changed after the read gets no token.
- Finding 5: the README and the port state each call's own time limit, under 2 s, as a condition for wiring.
- Finding 6: the 2 s count one registry call; a slow grant store or signer is no longer reported as a late registry. A clock that goes back at any point since the mint began is still refused.
- Finding 7: Q-934 to Q-937 for the founders. Q-937 adds to the review: the AI gateway refuses a thread id that differs from the token's, so with a null thread id the scheduler has to stop sending the run id as thread id.
- main was merged into the branch, because both add rows at the end of `docs/open-questions.md`.

Also touched: services/control-plane/identity/service.py, docs/decisions/ADR-0120-agent-run-tokens.md, docs/open-questions.md.

Next step: a short re-check of this head, Eldon's line-by-line review (Tier 3) and the partner's review; ADR-0120 acceptance; answers to Q-934 to Q-937. Before any route: a durable grant store and run registry (Q-151), and verify reads the run state.

## Line-by-line changes (2026-12-24)
Made by claude-sonnet-5-6 (worker subagent).

- `IdentityService.decision` takes the audit reason only from an `IdentityError`, so an outside error cannot put its text in the line (test seen failing first).
- Correction to Finding 6 above: a clock that goes back below the mint's start, or during a registry call, is refused. A jump back that stays after the start and between two calls is not seen.
- ADR-0120 (still Proposed): item 6 names the second check of Q-936 as a proposal; Consequences no longer lists the mint caller check as owed and names IDN-079.
- Second read (claude-opus-5-6), its words applied by claude-sonnet-5-6, text only: Q-936 and the README name the wider risk; the proposed second check now comes before any route accepts a run token (ADR-0120 item 6); README run rules and ADR-0120 Consequences corrected.

## After the partner's approval (2026-12-24)
Made by claude-sonnet-5-6 (worker subagent), for the three Low findings at 96648a56: ADR-0120 (still Proposed) Consequences names both fixes for a stopped run again (verify reads the run state, or the run service bumps the grant version on stop); the README asks for exact, byte for byte comparison of tenant and run ids; a test fails if an end stops raising the version (seen failing with the raise removed).
