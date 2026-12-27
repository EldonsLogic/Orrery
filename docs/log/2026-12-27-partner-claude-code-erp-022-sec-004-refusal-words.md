# Session log: erp-022-sec-004-refusal-words

Date: 2026-12-27
Author: partner
Tool and model: claude-code (triage and fix design: Claude Sonnet 5.5; applied by the coordinator, Claude Opus 5.6; read by Claude Opus 5.5)
Plan IDs: ERP-022

## Summary
The weekly live isolation run (SEC-004, GitHub Actions run 52095293680) went red without an isolation defect: since #1029 the engine words its refusals in Arabic by default, and two rows of the attack table expected the English words "is not whitelisted". The rows now expect the name of the refused function, which the message prints in every language. Status 403 is checked first, as before.

## Files touched
- `apps/engine/change_engine/change_engine/tests/live_sec_004_bench_attacks.py`: one constant, used in the two rows of `SEC021_OWNER_ANSWER` that answer 403.

## Decisions
- None. Provisioning the test sites in English was rejected: it would hide what Arabic-first customers get.

## Tokens or cost
Unknown.

## Next step
A manual run of `sec-004-live-isolation.yml` on this branch must be green before the merge. ERP-022 goes on with #1047 and #1033.
