# Session log: opr-021-taint-reconcile

Date: 2026-12-18
Author: eldon
Tool and model: claude-code (Claude Opus 5.5; advisor Opus)
Plan IDs: OPR-021

## Summary
Reconciled Tool API section 4.1 with section 10 per the Q-900 answer (option c, keyed on risk class): a tainted human call runs only on R0 and R1 tools with no ledger, tax, external-send or export effect, and `tainted` defaults to true for every caller. The contract now states what `toolapi/calls.py` `_gate` already enforces; a contract test pins the two together. Tool API 0.5.0 to 0.6.0.

## Files touched
- contracts/tool-api.md: version 0.6.0; section 4.1 default and human taint rule; section 5 and section 10 point at 4.1.
- contracts/README.md: Tool API row 0.6.0 (needed by the version bump; outside the brief's path list, one cell).
- contracts/tests/test_tool_api_taint_rule.py: new; pins the wording and drives `_gate` over the Q-900 cases.
- contracts/tests/test_tool_api_r4_split.py, contracts/tests/test_tool_api_draft_discard.py: version pin 0.6.0.
- docs/decisions/ADR-0132-tainted-human-calls-by-risk-class.md and INDEX.md: new ADR, Proposed.

## Decisions
- [ADR-0132](../decisions/ADR-0132-tainted-human-calls-by-risk-class.md) (Proposed): records the Q-900 answer; reads "R1" in the answer as R0 and R1, and refuses tainted human R2, as the code does.

## Delegated tasks
- Advisor (Opus) before the approach: confirmed scope, the R0 and R2 readings, the default wording and the README pin; no subagents.
- Advisor (Opus) before done: scoped the request-body rule back to agent-class callers, and stated that a tainted `approval.decide` is refused outright with no recorded-approval escape (4.1, section 10, ADR-0132 items 1 and 3, test asserts).

## Tokens or cost
Unknown.

## Next step
- Independent security review of this PR by a different model, then Eldon's line-by-line review (Tier 3). Row OPR-021 stays doing.
- Small follow-up: `services/operate/tests/toolapi/test_tool_calls.py` line 152 comment still cites the old 4.1 wording; fold into the next OPR-021 PR.
