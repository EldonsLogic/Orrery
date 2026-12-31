# Session log: plt-056-run-stores

Date: 2026-12-31
Author: eldon
Tool and model: claude-code / opus-5-6
Plan IDs: PLT-056

## Summary
Built the durable store for agent grants, confirmed schedules and runs on PostgreSQL, with a witness against restored old copies. The token of an ended run is now refused at once. No route accepts a run token, and no chat run can be started.

A first version on SQLite (commit ebf4ca641) was replaced after the partner side's reading of the row (comment 8255217716 on PR #950). It said that only the gateway's budget store has a database server. That was wrong: the channel stores of OPR-015 have one.

## Files touched
- services/control-plane/identity/migrations/: new, store and witness, forward and back
- services/control-plane/identity/agent_store.py (port and fake), agent_pg.py (client): new
- services/control-plane/identity/agent_tokens.py, run_registry.py: owner, expiry and terms on a grant; session id or schedule id on a run; verify reads the run
- services/control-plane/requirements.txt: new, asyncpg 0.32.0, which the repo already uses
- services/control-plane/tests/identity/: one contract test on fake and PostgreSQL, a PostgreSQL test, their harness; the run token tests got the new fields
- .github/workflows/tests.yml: one step with a real server; .github/dependabot.yml: watches the new requirements.txt
- services/control-plane/README.md, docs/decisions/ADR-0120-agent-run-tokens.md (stays Proposed), docs/PLAN.md, NOTICE.md, docs/legal/licence-register.md

## Decisions
- ADR-0120 item 7 (Proposed): PostgreSQL, three logins held by identity, a witness for each company, confirmation of the whole schedule. Chosen by the coordinator on Eldon's general word; not read by him.
- Two pull requests. The check of who asks, the owner's confirmation and the scheduler's side are the second.
- PLT-056 stays `doing`.

## Security review of the own diff
- Not a review by another model (RULES 42); that is still to come.
- The SQL has been parsed on this machine, not run. The first run on a real server is the step on GitHub.

## Left open
- See the README section and "Still owed" in ADR-0120. No open plan row owns a lasting chat store.

## Tokens or cost
Unknown.

## Next step
PLT-056: read the PostgreSQL step on GitHub, then review by another model, then the second pull request.
