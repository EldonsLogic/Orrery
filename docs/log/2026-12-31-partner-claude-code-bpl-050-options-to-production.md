# Session log: bpl-050-options-to-production

Date: 2026-12-31
Author: partner
Tool and model: claude-code / opus-5-5
Plan IDs: BPL-050

## Summary
BPL-050 to the end of its row on the engine side: option steps proven on the pinned bench and allowed outside dev and
test; the plan reads every option step on the engine (L1, L3); derived reorders must come in pairs; an embedded inverse
must have its forward's schema. One known limit stays: a single option removal is refused until the compiler derives the
option reorder in both directions.

## Files touched
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: `_option_plan` (one read-only judge for the write
  and the plan; L1 drift refusal), `option_refusals` (the plan's read, the stored inverse included), option kinds moved
  into `ENGINE_STEP_KINDS` (gate lifted)
- apps/engine/change_engine/change_engine/adapter/engine.py: `_evaluate` calls `option_refusals` and
  `_unpaired_reorders`; the adapter's own production lock keeps only the no-write kinds; an embedded inverse must carry
  its forward's `artifactSchema`
- apps/engine/change_engine/change_engine/adapter/README.md: "Option steps on the engine (BPL-050)" and known limits
- apps/engine/change_engine/change_engine/tests/test_bpl_050_options_real_bench.py (new, real bench, 9 tests)
- apps/engine/change_engine/change_engine/tests/test_bpl_050_options_production.py (new, offline, 29 tests)
- apps/engine/change_engine/change_engine/tests/test_bpl_050_value_keys.py: shapes paired, gate tests turned round
- infra/dev/docker/run_real_bench_ci.py: the new bench module in the CE-SEC-005 list (limit unchanged, measured)
- .github/workflows/tests.yml: the new offline file in its run line

- apps/engine/change_engine/change_engine/tests/test_erp_046_component_binding.py: expectations follow the new
  behaviour (inverse reorders in hand-built samples, the native-field test also checks the plan refusal, the
  production-kinds test expects the option kinds)

### Fix round 1 (first full read of the pull request)
- .github/workflows/tests.yml: the new real-bench file named in the live-only list, so the suite picker maps it
- apps/engine/change_engine/change_engine/adapter/engine.py: `_unpaired_reorders` judges every inverse option reorder on
  the engine, derived or not; on the engine a forward reorder without `derivedFrom` also needs its inverse partner; a
  field reorder that names a key the Blueprint does not hold answers `definition_conflict` at plan (contract 9.4 item 6)
- apps/engine/change_engine/change_engine/adapter/README.md: the BPL-050 section moved to the end (it had split the
  section before it); the pairing and order rules as they now hold
- apps/engine/change_engine/change_engine/tests/test_bpl_050_options_production.py: tests for each new rule
- apps/engine/change_engine/change_engine/tests/test_bpl_033_slice2_phantom_steps.py: two hand-built samples get the
  reorder partner the rule now asks for
- apps/engine/change_engine/change_engine/tests/test_bpl_050_value_keys.py, test_erp_046_component_binding.py: the
  same for their samples; the module docstring of test_bpl_050_value_keys.py follows the lift
- Tests of this round: test_bpl_050_options_production.py now 36 tests; the BPL-050, BPL-033 and ERP-046 offline files
  1393 passed; adapter conformance 438 on both harnesses; the engine test folder the same single failure (render
  worker) and the same bench-only collection errors as the base; the new pairing rule run over the 175 incremental
  artifacts the compiler's own tests compile: it refuses only split Link cycle compiles, which the compiler makes only
  for an adapter that states `splitLinkCycles` (this one does not); each new guard switched off once turns a named test
  red. The real bench was not run again after this round: the CI real-bench job confirms the new head.

### Fix round 2 (2026-12-31)
- 2026-12-31: steps out of the contract's phase order (9.4 items 1 and 2) are refused at plan in an artifact with a
  field reorder or an option step, forward and stored inverse (engine.py `_out_of_phase`, `STEP_PHASES_V1`; README;
  tests in test_bpl_050_options_production.py; the ERP-046 `_paired` helper keeps the inverse in phase order).

## Decisions
- None new. Contract 4.3 has overtaken the row's "list 0.2.0": an adapter that lists 0.3.0 receives 0.3.0 artifacts,
  which may carry derived reorders, so this adapter keeps contract 0.1.2 and 0.3.0 and does not list 0.2.0. Mixed minors
  were refused already (pinned on the engine adapter too). ADP-C-072 passes on both harnesses.

## Tests
- Real bench, own stack (127.0.0.1, own project name and port): the new module passed with `CHANGE_ENGINE_ENV=test`
  before the lift and with the backend in production after it (the module asserts that); at the end 9 of 9
  in 15 s, among them a removal of two options in the shape a compile of the sample Blueprint gives, and a reorder on a
  type the engine does not hold. The BPL-027 bench class, which also goes through the changed plan: 33 of 33. The whole CE-SEC-005 list once: 234
  tests in 631 s locally; the same list took 258 s in CI on 2026-12-31, and the new module about 13 s locally, so the
  390 s limit stays.
- Offline: the engine test folder against the base: the same one failure (render worker) and the same collection
  errors, plus the new bench file's, both without and with the ERP-046 pull request's own commits (with the ERP-046
  test patch named in the pull request); the adapter conformance suite 438 passed on `make_harness` and
  `make_frappe_harness` in both cases.
- Each new guard switched off once: each turns at least one named test red.

## Known limits
- A single option removal is refused at plan (`definition_conflict`) until the compiler derives `option.reorder` in both
  directions for every change of an option list (Eldon's lane).
- A record that holds a quarantined option keeps its value, but saving it again through the engine's own checks is
  refused until a person picks one of the offered values (seen on the bench).

## Tokens or cost
Not measured.

## Next step
The compiler change for a single option removal (Eldon), then a bench case for its rollback; BPL-050 can then be set
`done`.
