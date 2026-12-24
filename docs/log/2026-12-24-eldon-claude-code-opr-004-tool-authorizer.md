# Session log: opr-004-tool-authorizer

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: OPR-004

## Summary
Built the authorizer behind the tool call service: who may call which tool, for which record, from live sources only; the chat runtime now reads `approval.agent_required`. Tier 3, draft PR, nothing is switched on.

Security review of b03a0856 (Claude Sonnet 5.6): 1 High, 2 Medium, 6 Low, all closed in the next push. Field rules now hold for the rows inside a record, items are read whole by everybody whose role may read them, and the recommendation to take `create` from the warehouse keeper is withdrawn.

## Files touched
- services/operate/toolapi/authorize.py: the decision (tool of the applied plan, roles, one scope, fields, records, places, what may be shown)
- services/operate/toolapi/controlplane.py: roles through the identity service, the flag, the agent's kill switch and grant
- services/operate/toolapi/calls.py: asks again just before a write and before a read is shown; loaded roles and the reason of a denial in the audit record
- services/operate/toolapi/errors.py, i18n/refusals.json: one sentence per refusal in English and Arabic (Arabic unreviewed)
- services/operate/runtime/allowlist.py: a write that wants a person is proposed
- services/operate/tests/toolapi/authz_world.py, test_authorize.py, test_authorize_table.py: the table over the sample plans and the ways around
- services/operate/toolapi/generate.py, shape.py, result.py: field rules for rows in `field_access` (`lines.unit_price`), set format 0.3.0; a rule for a field that is not there gives no tool set
- services/operate/privacy/fields.py: the same rule before a result reaches the model
- services/operate/tests/toolapi/test_authorize_fields.py, test_authorize_agents.py; tests/privacy/test_privacy_fields.py
- contracts/tool-api.md (0.7.0), contracts/README.md, contracts/tests/test_tool_api_row_fields.py and the three tests that pin the version
- docs/decisions/ADR-0153-who-may-call-which-tool.md (Proposed), INDEX.md, docs/PLAN.md, README.md, agent-runtime.md
- evals/harness/tool_catalog.py, evals/sets/agent_behaviour/tools.json, synthetic_tools.json, evals/tests/test_deterministic_boundary.py: the eval tool catalogue carries the generator's `agent_required` and is checked against it; no case, floor or baseline changed
- .github/workflows/tests.yml, scripts/tests/test_services_ci_filter.py: a change of the Discovery template also runs the operate suite, because the table test reads it

## Decisions
- ADR-0153, Proposed (the coordinator fixed the numbers 0149 to 0154 for tonight's open PRs).
- First CI run (cb2c67421): five of my tests were wrong or too narrow (cancel verbs wait for the approval store, a fake that still answered `True`, a wrong tenant state, a warehouse of the wrong branch in the sample arguments), and four eval cases showed that the eval tools did not carry `agent_required`. Fixed. The CMP-046 step was red on main too.
- Second CI run (c1d3018e5): the table test found that the sample trading plan lets a warehouse keeper create a delivery note and a goods receipt whose customer or supplier the role may not see. Refused, pinned in the test, asked as question 2 of ADR-0153.
- PR #933 merged tonight; the authorizer now asks its kill switch and its grant (`RunGate`), and changes nothing in `runtime/kill_switch.py`.
- The minimal sample plan already carried such a rule and the tools lost it: the keeper may not see the item's selling price, and the order lines of that plan are made of the item.
- Records without a place in the table test (customers, items, price lists) showed that a branch sales manager can make no quote, order or credit note: open question 4 of ADR-0153.
- Eldon's side answered questions 1 to 3 on the general word of 2026-12-24; the partner's answer is pending and the ADR stays Proposed.
- The live feed (#1013) has its own rule for places. The PR that merges second makes it one rule; this branch does not touch its files.
- CI at 42f8b0fee: three contract tests pin the version of the Tool API and were still at 0.6.0. Moved to 0.7.0, with a test for the new wording; the note on the set format in `signing.py` follows too.
- Re-check of c53655729 (Claude Sonnet 5.6): all nine findings closed, RULES 42 passed, one new Low: plain numbers such as `buy_rate` and a link to the supplier reached a person with a narrow scope. Closed: a shared item now shows a short list of numbers and plain fields, everything else stays out.
- ADR-0153 questions 2 and 4 are answered on Eldon's general word of 2026-12-24, with the reviewer's conditions; both are written down as not built. The partner's answer to questions 1 to 4 is pending.
- The publish and apply path for OPR-021 is left out for size; the PR lists what it needs.

## Tokens or cost
Unknown.

## Next step
OPR-004: the security review and Eldon's line-by-line read of the PR; then the record reader over live data and the engine port (duty b).
