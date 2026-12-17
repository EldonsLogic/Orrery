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
