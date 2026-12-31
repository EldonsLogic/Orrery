# Session log: erp-046-refusal-on-by-default

Date: 2026-12-31
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: ERP-046

## Summary
- ERP-046 last piece: the pre-binding refusal (ADP-C-075) is on by default in every build; off only by name in a test build (harness.make_old_sample_adapter, run-(1) factories).
- 25 test builds keep it off, each shown needed; 4 of them only show on MariaDB (ran locally on 11.4, 68 passed).
- Adapter folder 5653 passed (same pre-existing failures as base), binding tests 290, conformance run (1) 438 x2, run (2) 30 (`-k "adp_c_075 or adp_c_069"`, as in test_adp_c_075_run_2; `-k adp_c_075` alone gives 29).
- Three guard mutations each turn named tests red. ADR-0106 and the contract unchanged (still true).

## Files touched
- apps/engine/change_engine/change_engine/adapter: engine.py, harness.py, README.md; ten test files beside it (erp_046_harness.py the tenth, fix round 1)
- infra/dev/docker/run_real_bench_ci.py (one comment)
- docs/runbooks/adapter-recovery-required.md (fix round 1: a workflow replacement is one plan since #1222; one held case)
- docs/PLAN.md: the ERP-046 row says what is built and what is left (it stays `doing`)

## Decisions
- None new.

## Tokens or cost
Unknown.

## Next step
The two points ADR-0106 also gives ERP-046: the 0.1.0 samples, and callers that name `artifact_schemas`. Eldon decides when R-036 closes; the row is still `doing`. ERP-053 (the served entry point) and ERP-054 (signature check) carry what follows.

## Fix round 2 (review of 6c2b85e5: one Medium, one Low, both in the runbook)
- The held case of a stopped workflow replacement now says which audit rows it is for, that the active workflow must differ from the step's id, that the rest of the configuration must equal base, and never to delete a workflow that is on; the adapter README points to these conditions. Line 56 says "the plan's two steps". Text only (Claude Opus 5.6, coordinator); checked by Claude Sonnet 5.5.
