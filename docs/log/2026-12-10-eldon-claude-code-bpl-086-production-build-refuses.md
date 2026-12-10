# Session log: bpl-086-production-build-refuses

Date: 2026-12-10
Author: eldon
Tool and model: claude-code (Claude Opus 5.5; read-only advisor consulted twice)
Plan IDs: BPL-086

## Summary
Closed the last open Medium from the partner's final #598 review (at `4450fd9f`: "nothing checks that the production build is the refusing one") and set BPL-086 `done`. #598 merged 2026-12-09 with every part of the row (compiled-artifact and adapter contract 0.3.0, `component_not_eligible`, ADP-C-074 to ADP-C-076, compiler binding, fake refusal, 0.3.0 samples, REG-011 admission check). Tier 3 (contract text).

## Files touched
- services/blueprint/tests/adapter/test_adp_binding.py: test first. The shared ADP-C-075 case, when `requires_binding()` is True, now also checks the `without_test_hooks()` instance: it must say it requires binding and must refuse on plan, preview, apply and rollback. Three new fake-only tests: a refusing fake passes the shared case; a harness whose production-like instance does not refuse fails it; one that claims to refuse but accepts fails it. The production-like instance is checked on a second tenant (`t_beta`), because the engine harness's instance shares the adapter's store (`db_path`); the helpers it uses (`provision`, `export_config`, `site_status`, `events()`) are not blocked by the engine's no-hooks build (`test_bpl_012_engine_adapter.py:377`). Mutation: with the new check removed, 8 of the new tests fail.
- contracts/engine-adapter.md: one sentence in ADP-C-075 that run (2) also checks the `without_test_hooks()` instance, plus an unversioned note after the 0.3.0 entry (precedent: the BPL-047 note). No version, schema or error change. Open #647 appends its 0.4.0 entry at the same spot: keep both on merge.
- services/blueprint/adapter/README.md: the `without_test_hooks()` row names 075.
- docs/PLAN.md: BPL-086 `doing` to `done`.

## Decisions
- The row's "example artifacts regenerated" was met by the approved variant in #598 (0.1.0 samples kept byte-identical for the real adapter, 0.3.0 samples added beside them and pinned by a derivation test).
- None new; within ADR-0106 (Proposed; done rows with a Proposed ADR are usual in PLAN.md).
- Carried to ERP-046 (partner, not edited here): the Low "`-k adp_c_075` does not select the rollback-of-an-applied-artifact case" needs a harness switch on the engine adapter, so ERP-046 needs its own test; renaming the fake-only test would let `-k adp_c_075` pass on the engine harness while proving nothing. The Nit (repeated plan check when binding is off) is left.
- Eldon's last line-by-line on #598 was at `9baf4a2f`, not the merged head `4450fd9f` (a merge with one hand-resolved `docs/risks.md` hunk, both rows kept).

## Tests
- services/blueprint/tests/adapter: 375 passed. tests/compiler run separately: passed.

## Next step
Tier 3: different-model review and Eldon line-by-line on this PR. ERP-046 (partner) adopts the two ADP-C-075 runs and its own rollback test.
