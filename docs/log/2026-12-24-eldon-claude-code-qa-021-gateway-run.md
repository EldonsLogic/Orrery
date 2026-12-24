# Session log: qa-021-gateway-run

Date: 2026-12-24
Author: eldon
Tool and model: claude-code / claude-sonnet-5-6
Plan IDs: QA-021

## Summary
The `arabic_core` eval can run against a real model through the metered gateway: off by default, spending limit per run, pass or fail from floors, stored report without text. Proven with a fake transport; no paid call.

## Files touched
- evals/model_arm/ (new): config (off), gateway run, provider connection
- evals/harness/{adapters,runner,__main__}.py: `gateway:<config>` adapter and `--dry-run`
- evals/sets/arabic_core/{thresholds.json,README.md}, evals/gate/floors.py: two new floors (null), guarded against loosening
- evals/README.md: the one real run; .github/workflows/tests.yml: gateway changes now run the eval tests
- evals/tests/test_qa021_gateway_run.py

## Decisions
- None. Open for Eldon: the safety and tool-choice floors, and the model for the real run.

## Tokens or cost
No paid model call.

## Next step
QA-021 left: the two floors, the one real run, the simulator rerun with engine-produced faults (Q-242, Q-362), the agent_behaviour real-model arm (Q-350), the report kept per release with the drop check (Q-460).
