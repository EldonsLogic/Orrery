# Session log: opr-004-tool-authorizer

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-004

## Summary
Built the authorizer behind the tool call service: who may call which tool, for which record, from live sources only; the chat runtime now reads `approval.agent_required`. Tier 3, draft PR, nothing is switched on.

## Files touched
- services/operate/toolapi/authorize.py: the decision (tool of the applied plan, roles, one scope, fields, records, places, what may be shown)
- services/operate/toolapi/controlplane.py: roles through the identity service, the flag, the agent's kill switch and grant
- services/operate/toolapi/calls.py: asks again just before a write and before a read is shown; loaded roles and the reason of a denial in the audit record
- services/operate/toolapi/errors.py, i18n/refusals.json: one sentence per refusal in English and Arabic (Arabic unreviewed)
- services/operate/runtime/allowlist.py: a write that wants a person is proposed
- services/operate/tests/toolapi/authz_world.py, test_authorize.py, test_authorize_table.py: the table over the sample plans and the ways around
- docs/decisions/ADR-0149-who-may-call-which-tool.md (Proposed), INDEX.md, docs/PLAN.md, README.md, agent-runtime.md
- .github/workflows/tests.yml, scripts/tests/test_services_ci_filter.py: a change of the Discovery template also runs the operate suite, because the table test reads it

## Decisions
- ADR-0149, Proposed.
- PR #933 is open on `runtime/kill_switch.py`, `runtime/schedule.py` and their tests; this branch stays out of those files.
- The publish and apply path for OPR-021 is left out for size; the PR lists what it needs.

## Tokens or cost
Unknown.

## Next step
OPR-004: the security review and Eldon's line-by-line read of the PR; then the record reader over live data and the engine port (duty b).
