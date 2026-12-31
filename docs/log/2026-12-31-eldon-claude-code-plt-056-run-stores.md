# Session log: plt-056-run-stores

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5-6
Plan IDs: PLT-056

## Summary
Built the durable store for agent grants, confirmed schedules and runs, the second check of a run (Q-936) and the scheduler's side of it, which is off by default. No route accepts a run token.

## Files touched
- services/control-plane/identity/agent_store.py: new, the SQLite store and its witness against restored old copies
- services/control-plane/identity/agent_runs.py: new, who may write, and the second check
- services/control-plane/identity/agent_tokens.py, run_registry.py: owner and expiry on a grant, session id or schedule id on a run
- services/operate/runtime/run_identity.py: new; schedule.py: optional `runs` port (start before the model port, end before the report, sweep each tick)
- Tests: test_agent_run_store.py, test_run_identity.py; the older run token tests got the new fields
- services/control-plane/README.md, docs/decisions/ADR-0120-agent-run-tokens.md (stays Proposed), docs/PLAN.md

## Decisions
- ADR-0120 item 7 (Proposed): one SQLite file as in ADR-0167; identity keeps its own record of each schedule, confirmed by the owner's session, because the runtime writes Operate's schedule file.
- PLT-056 stays `doing`: the acceptance of ADR-0120 is part of the row and is the founders' to give.

## Security review of the own diff
- Found and fixed: the approval of a new grant was bound to an id made inside the same call, so no real approval could have matched it. The id now comes first (`new_grant_id`).
- Eleven guards were removed one at a time in a copy. Ten were caught; the status check in the claim was not, and has a test now.
- A review by another model (RULES 42) is still to come.

## Left open
- What a host must bring, and what stays exposed, is listed in the README section. A token still works for up to 300 s after its run ended.

## Tokens or cost
Unknown.

## Next step
PLT-056: review by another model, then both founders' answer on ADR-0120.
