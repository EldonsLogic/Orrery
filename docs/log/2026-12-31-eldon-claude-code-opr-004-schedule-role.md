# Session log: opr-004-schedule-role

Date: 2026-12-31
Author: eldon
Tool and model: Claude Code / Claude Opus 5.6
Plan IDs: OPR-004

## Summary
Port duty (d) of OPR-004: on every call of an agent the authorizer looks up the one role the agent works with and that its person still has it, and gives no more than that role.

## Files touched
- `services/operate/toolapi/controlplane.py`: `AgentTask` and `agent_role`; the source of tasks is an injected port.
- `services/operate/toolapi/authorize.py`: the agent's role has to give every tool the call needs, and only it goes on to the engine; the person's other roles still count against the call.
- `services/operate/agentdefs/desk.py`: sends the agent's id with every call. Its own look at the role stays.
- Tests: `tests/toolapi/test_authorize_agent_role.py` and `tests/agentdefs/test_pilot_authorizer.py` (new), `test_authorize_agents.py`, `test_authorize_table.py`, `tests/agui/test_updates_places.py`.
- `services/operate/README.md`.

## Tests
Local, Python 3.12: `services/operate/tests/toolapi` 2368 passed, `tests/agentdefs` 353, `tests/agui` 604 (22 skipped), `tests/runtime/test_redact.py` and `services/studio/tests/test_practice_plan_tools.py` 427. Every guard was removed once and a test failed.

## Decisions
- None. Two strict readings: the rule holds for every agent call, a scheduled one or not; and an agent is refused where its person is refused for roles with different scopes.

## Tokens or cost
Unknown.

## Next step
OPR-004 stays `doing`. A scheduled run has no session of its person, so its calls stay refused until the run token of PLT-056 is wired for tool calls and for the on/off flag. The source of tasks reads the stored grant once PLT-056 is on `main`.

## Later the same day: the engine port's fix round merged in
- `opr-004-engine-port` is merged into this branch. `tests/toolapi/test_engine_port_agent.py` (new) holds both together: an agent's write reaches the store with its one role, and a record named in a field is judged with that role too, also when it moves before the write.
- Merged code, local, Python 3.12: `tests/toolapi` 2430 passed, `tests/agentdefs` and `tests/agui` 957 (22 skipped), `test_redact.py`, `test_practice_plan_tools.py` and the blueprint engine guard 483, `marketing_guards` 1581. The store behind the port is still a made-up one.

## 2027-01-01: fix round after the second review by Claude Sonnet 5.6
- `services/operate/toolapi/authorize.py`: for an agent the whole question is asked for its one role alone and for its person with all roles; both have to allow, the answer passes both, and the engine gets the tool of the role alone.
- `tests/toolapi/test_authorize_agent_view.py` (new) compares every tool for every pair of roles on three plans, and reads, lists, refusals and the audit through the call service. `tests/agentdefs/test_pilot_authorizer.py`: a pilot run reads and drafts the same when its person has a second role.
- `services/operate/README.md`: an agent's stop switch, grant and role are named among what is asked right before a write and not in the same step.
- ADR-0153 (Proposed): a part of its own, A1 to A4, on the one role of an agent and what is needed before its call can pass.
- Local, Python 3.12, final code: `tests/toolapi` 2441 passed, `tests/agentdefs` and `tests/agui` 960 (22 skipped).

## 2027-01-01: after the approval by Claude Sonnet 5.6
- `authorize.py`: an answer about an agent's role that is not the plain name of a role the person holds now refuses the call (`agent_role_unclear`), with tests for eleven odd answers on a read and on a change.
- `calls.py` (docstring), `README.md`, ADR-0153: what the port behind a platform list owes, and what of the role's source is not built.
- A test of its own for a field that code reads through a link.
