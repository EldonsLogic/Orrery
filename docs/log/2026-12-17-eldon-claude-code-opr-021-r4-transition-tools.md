# Session log: opr-021-r4-transition-tools

Date: 2026-12-17
Author: eldon
Tool and model: claude-code (Opus 5.5, subagent of the coordinator)
Plan IDs: OPR-021

## Summary
Slice of OPR-021 (Tier 3, tool permission model): Q-104, each R4 workflow transition is its own tool `<entity>.transition_<id>`, and the checker refuses a set that bundles them again or whose `transition_id` enum differs from `transitions[]` (`TAPI-TRANS-003`). ADR-0128 Proposed, Tool API 0.4.1 to 0.5.0.

## Allowed paths (listed before editing)
- services/operate/toolapi/ (gen_transitions.py, gen_util.py, shape.py, check.py) and services/operate/tests/toolapi/
- services/blueprint/simulator/plan.py and services/blueprint/tests/simulator/test_sim_plan.py (the planner looks transition tools up by name)
- contracts/tool-api.md, contracts/README.md, contracts/tests/ (contract text for the split)
- docs/decisions/ADR-0128 and INDEX.md, docs/PLAN.md (OPR-021 row text), docs/log (this file)
- All in Eldon's lane except the shared docs paths; no cross-lane edit.

## What was already done on the row (checked on origin/main)
- R3 floor for ledger and stock postings: #467, #634 (OPR-028). Component version from the compiled artifact: #650 (`test_compiled_source.py`). Fixture guard: `test_q108_confirmations.py`. Signed stored sets: #650, #748. Q-613 and Q-557: #767. Q-900 answered: #771.
- Q-157 and Q-162 (publish wiring) stay blocked: they need the OPR-004 compile path, and OPR-004 depends on ERP-008 (partner, todo). Nothing built for them.

## Files touched
- services/operate/toolapi/gen_transitions.py: R4 moves emitted as their own tools; shared-tool emission moved into `_transition_tool`
- services/operate/toolapi/gen_util.py: `split_name`, `is_transition_tool`; shape.py: split tools keep `transitions`
- services/operate/toolapi/check.py: `_check_split` (TAPI-TRANS-003), split verb routed to the transition recompute
- services/blueprint/simulator/plan.py: a mapped transition resolves to its split tool; simulated_port.py: per-transition lookup keyed on `transitions`, not the name suffix
- tests: new test_r4_transition_split.py (6 tests), contracts/tests/test_tool_api_r4_split.py (2), one simulator test; old tests updated where they read R4 moves from the shared tool (tool count 88 to 91, `sales_invoice.transition` now R3 and agent-creatable, the R4 tool still `permission_denied` for agents in the call service)
- contracts/tool-api.md (0.5.0, sections 1.1 and 3), contracts/README.md, contracts/tests/test_tool_api_draft_discard.py (version check accepts 0.4.1 or later)

## Tests
Tests first: the 6 new toolapi tests and the simulator test failed before the code. `services/operate/tests` 3259 passed, 13 skipped; `services/blueprint/tests` 4476 passed; `evals/tests` 611 passed, 22 xfailed; `contracts/tests` 1337 passed; `services/operate/tests/toolapi` 1198 passed; discovery 821, control-plane 1494, gateway 145 passed. Not run: web/app (its tools.json fixture is static, not generated).

## Decisions
- ADR-0128 (Proposed): name `<entity>.transition_<id>`, R4 only, shared tool omitted when every move is R4, enum check added.

## Tokens or cost
Unknown.

## Next step
Independent Opus security review and Eldon's line-by-line (Tier 3). OPR-021 remainder: per-transition rules in the call service, Q-157 and Q-162 once OPR-004 lands, contract 4.1 versus 10 reconciliation (Q-900 condition).

## Review round 1 (Fable security review of #783, APPROVE with M1, L1 to L4)
M1: `_ID`, `_NAME` and the shape patterns end in `\Z`, so an id or tool name with a trailing newline is refused by the generator and the checker. L1: tool names are unique after trimming and lower-casing (`TAPI-NAME-001`) and capped at 64 characters (`TAPI-NAME-004`, generator and checker; contract section 2 and ADR-0128; the longest fixture name is 42). L2: the simulated port again refuses a `.transition` tool without `transitions`. L3: `web/app/src/records/actions.ts` reads the split tools too (vitest test). L4: a pre-0.5.0 signed set with a bundled R4 move is refused on load (`TAPI-TRANS-003`); the consumer test isolates the `transitions` key; the OPR-028 contract test pins 0.5.0 strictly. Tests first: 3 failed before the fix (newline, cap and uniqueness, port), plus the web test; the signed-set and isolation tests guard behaviour that already held. Suites: operate 3262, blueprint 4478, contracts 1337, evals 611, discovery 821, control-plane 1494, gateway 145, web vitest 1163 passed.

## Review round 2 (Sam's Fable 5.2 security review of #783, APPROVE, Medium 1 and 2, Low 1 to 5)
Medium 1: the checker collects transition ids and state kinds per entity across its shared and split tools (`TAPI-TRANS-002`); two tests (a `paid` to `archived` move relabelled into the shared tool as R3, and an R3 copy of a split R4 id in the shared tool) failed before the fix. Medium 2: already done in round 1 (records screen reads split tools); ADR-0128 item 5 names it. Low 1: injection map `invoice.cancel` points at `sales_invoice.transition_cancel_invoice`. Low 2: the one-transition case adds the second id to the enum so only the length check fires. Low 3 and 4: ADR-0128 notes dedup keyed by tool name and cites AP-FIN-01 and AP-FIN-02 (no action-policy row for a stock transfer yet). Low 5: PR body names the Fable review. Suites run separately: see the next lines.
Suites: operate 3264 passed, 13 skipped; blueprint 4478; contracts 1337; evals 611, 22 xfailed; web records vitest 52.
Eval floor check: invoice.cancel remap recorded in evals/gate/baseline-history.json (requested by sayegh9 as his Low 1; the remap at 86b89a4e was reviewed and agreed by sayegh9 at 00d70f13).
