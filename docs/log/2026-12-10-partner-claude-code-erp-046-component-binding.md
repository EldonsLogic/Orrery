# Session log: erp-046-component-binding

Date: 2026-12-10
Author: partner
Tool and model: claude-code / opus-5.5, reasoning effort 40 (implementation sub-agent of coordinator 118; advisor tool, model not shown)
Plan IDs: ERP-046

## Summary
The engine adapter now speaks contract 0.3 and checks component certification levels on every plan, preview, apply and rollback, after the integrity and target checks (contract 4.4, ADP-C-074 to ADP-C-076). Every build without test hooks, so every production build, refuses a pre-binding artifact (schema 0.1.0 or 0.2.0) on a production site (ADP-C-075 as a MUST), rollback included. The bench case is not done: the row stays `doing`.

## Files touched
- `apps/engine/change_engine/change_engine/adapter/engine.py`: lists contract `0.1.2` and `0.3.0`, artifact schemas `0.1.0` and `0.3.0` (0.2 stays unlisted, BPL-050). `_prechecks` refuses a request whose contract minor differs from the artifact's schema minor (`unsupported_contract_version`). New `_check_eligibility` runs right after `_check_target`, in the order 4.4 gives: an unknown site class refuses (`component_not_eligible`, pointer `/components`), then duplicate or unsorted component ids of the artifact and of its inverse (`invalid_request`, `/components` or `/inverse/components`), then each level and digest (pointer `/components/<i>` or `/inverse/components/<i>`, never the level or the digest). A 0.3.0 component without a level or a well-formed digest is refused even when no schema validator is loaded. New `require_binding` flag: always on without test hooks, a `ValueError` if a build without hooks asks for it off; a test build defaults to off so the existing 0.1.0-on-production tests keep running. 9.4 item 6 (owed by any adapter that lists 0.3, contract 4.3): `_evaluate` replays the steps on a copy of the site and blocks a `field.reorder` or `option.reorder` whose `order` is not exactly the active keys when it runs (fields by id, options by value), with `definition_conflict`; once the copy cannot model a step, later reorders are blocked (fail closed).
- `apps/engine/change_engine/change_engine/adapter/harness.py`: `requires_binding()` returns the adapter's own flag. `without_test_hooks()` with a `production_store` builds the production configuration (environment `production`, no hooks, one tenant-bound store per tenant, ADR-0041). Without one it keeps environment `test` (see question 2).
- `apps/engine/change_engine/change_engine/tests/erp_046_harness.py` (new): `make_refusing_harness()` for ADP-C-075 run (2) and `DurableStandIn`, a tenant-bound SQLite store that passes the production store guard offline (the pattern of `test_erp_026_review_fixes._FakeDurable`; test code only).
- `apps/engine/change_engine/change_engine/tests/test_erp_046_component_binding.py` (new, 68 tests): every refusal of the row on all four operations, forward and inverse, unknown class (written through the store), draft outside sandbox, missing level or digest (with and without the schema), integrity and target first, eligibility before the site checks, ADP-C-076 before any level, pre-binding refusal on production for the refusing test build, a hooks-off dev build and the production configuration, rollback of an applied 0.1.0 artifact once the refusal is on (refused on production, allowed on sandbox; the #598 Low), a full bound initial build, apply and rollback in the production configuration, the switch, the harness, run (2) as a subprocess, and the 9.4 reorder check.

## Tests run
- Failing first: the new file before any code change gave 64 failed, 4 passed (the 4 are version-pairing cases the old engine already refused because it listed no 0.3).
- After: the new file 68 passed.
- Engine tests (`apps/engine/change_engine/change_engine/tests`, `--continue-on-collection-errors`): before 1943 passed, 83 skipped, 5 collection errors; after 2011 passed, 83 skipped, the same 5 collection errors (files that import a real engine or a live database: `test_bpl_068_real_bench`, `test_ce_sec_007_live_suite_opt_in`, `test_erp_020_route_guard`, `test_erp_020_wsgi_guard`, `test_live_mariadb_suite_b`). No test changed result.
- ADP-C-075 run (1), the whole shared suite against the test build with the refusal off (`requires_binding()` False): `PYTHONPATH=services/blueprint:apps/engine/change_engine ADAPTER_HARNESS=change_engine.adapter.harness:make_harness python3 -m pytest services/blueprint/tests/adapter -q`: 383 passed. The same with `make_frappe_harness` and `CHANGE_ENGINE_ENV=test`: 383 passed. ADP-C-074 and ADP-C-076 now run in full on the engine (it lists 0.3), not as `unsupported_contract_version`.
- ADP-C-075 run (2), only the ADP-C-075 cases against the refusing build (`requires_binding()` True, `without_test_hooks()` in the production configuration): `PYTHONPATH=services/blueprint:apps/engine/change_engine ADAPTER_HARNESS=change_engine.tests.erp_046_harness:make_refusing_harness python3 -m pytest services/blueprint/tests/adapter -k adp_c_075 -q`: 29 passed, 354 deselected, none skipped. The same run is `test_adp_c_075_run_2` in the new file.
- Compiler (read only, `services/blueprint/tests/compiler` and `compiler_snapshots`): 281 passed. None of them reads the engine adapter's capabilities: the compiler emits 0.3.0 for a sandbox target only when the caller passes that target's `artifactSchemaVersions`, and no caller (engine tests `test_bpl_027`, `test_bpl_008`, Studio) passes the engine's list. So listing 0.3.0 changes no compiler or golden-path test.

## Decisions
- Contract 4.3: listing 0.3 owes the 9.4 active-key check, which the engine did not have (BPL-050, todo). Done here as a fail-closed minimum on plan; BPL-050 keeps the rest (options keyed by value in execution, reorder in the engine backend, derived reorder restore, bench proof).
- Test builds keep accepting pre-binding artifacts by default; the switch exists only with test hooks (ADP-C-069).

## Questions to the partner (no plan row added: RULES 53 and away mode)
1. Forged levels (BPL-086 limit, contract 4.4 "Limit"): the level is the sender's claim. The content hash is computed by the sender and `integrity.signature` is null, so whoever can alter an artifact can raise a level and reseal it. Artifact signing (16.8) has not landed. The row says ERP-046 "opens a signature-check follow-up row if signing has not landed": should that row be opened, and by whom?
2. `make_harness()` and `make_frappe_harness()` take no arguments and are what CI and two older engine tests call; offline there is no tenant MariaDB, so their `without_test_hooks()` stays environment `test` (same refusal, not the production store rules). Run (2) uses the production configuration through `make_refusing_harness`. Keep it so, or give CI a MariaDB for the conformance steps?

No production site exists yet (dev hosts, synthetic data only), so no applied pre-binding artifact on a production site needs a rollback (the contract 4.4 hazard).

Where the refusal holds: no served module builds the adapter yet (outside `adapter/harness.py`, `proofs/` and tests, nothing in `apps`, `services`, `infra` or `scripts` constructs `ChangeEngineAdapter`). The refusal is tied to "no test hooks". Test hooks stay possible where `CHANGE_ENGINE_ENV` is unset and the caller passes `test_hooks=True` (`store_api.is_production`, existing ADR-0041 rule), and such a build accepts pre-binding artifacts unless it also passes `require_binding=True`. The future serving entry point must build without test hooks.

## Not done
- The bench case: the real-bench workflow runs `infra/dev/docker/run_real_bench_ci.py` (`.github/workflows/real-bench.yml:38`), which lists its test modules by name (`run_real_bench_ci.py:510-513`), so a bench case needs an `infra/` edit this task may not make. It is the next slice; ERP-046 stays `doing`. Note for it: `proofs/phase0_bench_proof.py` builds `ChangeEngineAdapter(test_hooks=True)`, where the refusal is off by default; a bench case must pass `require_binding=True`.
- CI wiring: the builder could not edit `.github/`, so coordinator 119 added the step "Engine adapter component binding (ERP-046, ADP-C-075 refusal)" to `.github/workflows/tests.yml` (engine job, after the frappe-harness conformance suite; it runs `test_erp_046_component_binding.py`, 68 passed locally). `.github/` is a shared path, so Eldon's review covers it.
- Size: about 500 changed lines excluding this log (adapter code about 135, new tests and fixture 362), above the 400-line guideline.

## Tokens or cost
Not measured. Advisor calls: 2 (one before the approach, one before done). `scripts/check_repo_hygiene.py` OK; `scripts/check_docs.py` 0 errors (1 warning in an older log, not this one).

## Next step
ERP-046 bench slice (real-bench proof of a refused pre-binding artifact and a bound apply and rollback); BPL-050 for the rest of the 0.2 reorder work.
