# Session log: opr-021-transition-calls

Date: 2026-12-19
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-021

## Summary
OPR-021 slice: the Tool API call service judges a workflow call on the one move it names instead of refusing every transition tool, so chat can move records through low-risk, unguarded workflow steps.

## Files touched
- services/operate/toolapi/transition_call.py: new; `narrow_transition` returns a copy of the tool with only the named move (its risk class and approval, agent flags the stricter of tool and move, `requires.roles` narrowed to the move's `allowed_roles`, `scopes_by_role` filtered); fails closed on a missing or duplicate id, malformed entry, a move rated above its tool, a tool without `approval.per_transition: true`, guards, approve or reject moves, approval steps, and an empty role intersection.
- services/operate/toolapi/calls.py: narrowing runs after schema and quantity checks and before the authorizer; authorizer, replay authorization, approval gate and engine see only the narrowed tool; `_gate` refuses a transition tool only when not narrowed.
- services/operate/tests/toolapi/test_tool_calls.py: per-transition tests (positive control, taint, refusals, lookup, roles, agents, split R4); the sweep covers every move of every generated transition tool with an independent statement of the rule.
- docs/PLAN.md: OPR-021 row, landed clause and what stays open.
- docs/open-questions.md: Q-918 (tool-level or per-move `agent_required` for agent moves).

## Decisions
- Readings recorded in the PR (no ADR: contract 1.1 already says the per-transition approval decides): guarded moves refused (contract section 3 says guards are evaluated by code; the call service has no record reader yet); approve and reject moves and approval steps refused until the approval store exists; agent moves use the stricter `agent_required` of tool and move, so they stay gated while the generator sets it true on every transition tool (contract 1.1 says the per-transition approval decides: open question Q-918).

## Tokens or cost
Unknown.

## Next step
OPR-021: Q-157 and Q-162 wiring after OPR-004; guard evaluation for guarded moves.
