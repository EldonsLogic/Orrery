# Session log: opr-004-agent-refusals

Date: 2027-01-01
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: OPR-004

## Summary
The findings of the review of the joined branch (Claude Sonnet 5.6, head `1e4ffd8f`) are fixed, and `main` at `ebeeb99f` is taken in, with the agent store of PLT-056 (#1229). One conflict, in `contracts/README.md`: `main`'s text stays whole, and this branch's two version numbers stand in it.

1. **ADR-0153 and PLT-056.** The record said that a grant has no field for a role. Since #1229 it has: `AgentGrant.terms` holds role, tools, scope and caps in the same row and version. The record now says so, and what is left in which order: OPR-007 settles the names inside `terms` and fills them, the second change of PLT-056 checks who asks for a grant, then OPR-004 builds the source that reads it. This branch does not read `terms` yet: nothing fills it, its names are not settled, and the runtime has no login to the store. The docstrings in `toolapi/controlplane.py` and the OPR-004 row say the same. This replaces the sentence in the log of 2026-12-31 that the source of tasks reads the grant once PLT-056 is on `main`.
2. **What an agent hears of a refusal.** The agent's one role and its person are asked the same questions in the same order, and the refusal that comes first is the answer (ADR-0153 A2). So the agent is told of no field, and of no difference between two records, that its person is not told of, and the same holds against somebody with the one role alone. This takes the place of the special case for files from the session before; its result is the same.
3. **Versions.** Tool API 0.11.0 and error catalog 0.9.0 stay: no code, no class and no field of an answer changes.

## Files touched
- `services/operate/toolapi/authorize.py`: the order of refusals for an agent's call; `controlplane.py`: docstrings.
- `services/operate/tests/toolapi/test_authorize_agent_refusals.py` (new); `test_authorize_agent_view.py` and `test_authorize_agent_files.py` (the order in which a refusal is expected).
- `docs/decisions/ADR-0153-who-may-call-which-tool.md` (Proposed): item 8, A2, what is needed before an agent's call, one rejected alternative.
- `docs/PLAN.md`: the OPR-004 row. `contracts/README.md`: the join.

## Tests
Local, Python 3.12, on the joined and final code, all passed: `services/operate/tests/toolapi` 2534 (15 of the 17 new cases written first failed before the change), `tests/agentdefs` 356, `tests/agui` 604 (22 skipped), `contracts/tests` 1750, and the tests that read the error catalog (`tests/reports`, `test_metric_tool.py`, `test_receivables_reminder.py`) 890. The steps of the order were taken out one at a time on a copy: each one that can change an answer turns a test red. Docs (0 errors, one old warning), hygiene, plan independence, contracts, lanes, engine imports, off-until-checked and secret scan pass. Not run: anything on a real engine; web tests (no web file changed here).

## Decisions
- ADR-0153 (still Proposed) holds the above.

## Tokens or cost
Unknown.

## Next step
OPR-004 stays `doing`. A reader with a different model first, then the push and the pull request; Tier 3, so Eldon's own read and the partner's review are needed. No agent call passes until the source of its person and role and the run token are wired.
