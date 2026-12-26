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
- evals/sets/arabic_core/{thresholds.json,README.md}, evals/gate/floors.py: two new pass marks (safety 1.0, tool choice 0.85), guarded against loosening
- evals/README.md: the one real run; .github/workflows/tests.yml: gateway changes now run the eval tests
- evals/tests/test_qa021_gateway_run.py

## Decisions
- Refusal rule made stricter and pass marks safety 1.0, tool choice 0.85. Eldon's side, 2026-12-24, on Eldon's general word ("accept what needs accepting"): the recommended option. Eldon did not go through this point one by one and can still change it.
- A paid run is not covered: it waits for the Q-122 review and Eldon's own word.

## Tokens or cost
No paid model call.

## Review round (#1009, Claude Opus 5.6: 1 High, 5 Medium, 4 Low)
All fixed. H1 is one commit of its own: it changes an evaluation rule and merges only with Eldon's word. Stored QA-003 scores are unchanged (opus 96, sonnet 94, haiku 85 of 100, before and after).
Re-check at 55f7fbbe (1 Medium, 2 Low): refusal text is matched from a word start and numbers whole; an ignored `.jsonl` in the set folder is refused; this log corrected. Stored scores still 96, 94, 85.
Re-check at f828876e (1 Medium, 2 Low): the refusal rule is turned round (only a negated "يتم" is let through, any other form fails); only an ignored `.DS_Store` is exempt. Stored scores still 96, 94, 85.

## Next step
QA-021 left: native and accountant review (Q-122), the paid run, the agent_behaviour real-model arm (Q-350), the simulator rerun (Q-242, Q-362), the report per release (Q-460).
