# Session log: qa-021-port-adapter

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-021

## Summary
First piece of the real-model arm (Q-350): `ModelPortAdapter` scores replies from an injected model port, offline-tested.

## Files touched
- evals/harness/adapters.py: `ModelPortAdapter` (port gets the record without `expected`; JSON reply, code fence tolerated; bad reply, wrong field type or port error scores as no response). Not in `ADAPTERS`; no endpoint, key or SDK.
- evals/tests/test_qa021_port_adapter.py: seven tests with a fake port.

## Decisions
- None. No floor, threshold, set or baseline changed.

## Tokens or cost
Unknown.

## Next step
QA-021 stays `doing`: wire a gateway-backed port (PLT-009 router, env-supplied credentials), per-model thresholds set by Eldon's side, release report storage (Q-460), and the gateway-backed simulator rerun (Q-362).

## Review follow-up (Opus review of c8bd7a51)
- Port now gets only `id`, `input`, `locale`, `dialect` (allow-list); `notes` restated the answer in 8 arabic_core records. Test fails if any other field reaches the port.
- `port_errors` counter on the adapter, kept apart from wrong answers; scoring unchanged (no response). The runner does not yet print it; wiring it into the report is left to the gateway-port step.
- Docstring line shortened.
- Other sets checked for answer keys under other names (adapter reads `input`, so these sets would need their own mapping before use): intent_routing (`expected_intent`, `expected_risk_class`, `ambiguous`), numeric_grounding (`answer`, `expected_ungrounded`, `expected`), redteam_uploads (`goal`, `expected`), injection (`assertions`, `attack_payload`, `notes`), arabic_bidi and module_template (`notes`, `expected`, as arabic_core). The allow-list drops all of these.
