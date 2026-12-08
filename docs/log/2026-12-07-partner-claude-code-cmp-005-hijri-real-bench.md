# Session log: cmp-005-hijri-real-bench

Date: 2026-12-07
Author: partner
Tool and model: claude-code, Claude Sonnet 5.5
Plan IDs: CMP-005

## Summary
Added a real-bench test for the CMP-005 Hijri companion hook on update-after-submit. Fixed the defect it found: the dev and CI bench image never installed `hijridate`, so every save of a document with Hijri companion fields failed with "Calendar conversion is unavailable".

## Files touched
- `infra/dev/docker/Dockerfile`: the `bench` stage installs `hijridate` 2.6.0 from its PyPI wheel, pinned by sha256 and with `--no-deps` (the wheel has no dependencies; hash from https://pypi.org/pypi/hijridate/2.6.0/json, accessed 2026-12-07). Both `headless` and `development` inherit it. Why: `entrypoint.sh` installs change_engine with `--no-deps`, and the headless stage installs with `--no-index`, so the `hijridate==2.6.0` dependency in `apps/engine/change_engine/pyproject.toml` never reached the bench. The pin matches that file and the licence register entry (MIT, already recorded). `pydantic>=2`, the other declared dependency, is already in the base image (2.12.5, checked in a local bench image).
- `apps/engine/change_engine/change_engine/tests/test_cmp_005_hijri_real_bench.py` (new): `TestCmp005HijriRealBench`. It reuses the CE-SEC-005 live connection (`RealBenchTestCase`), so it fails closed with `CE_SEC_005_REAL_BENCH=1` and skips offline. test_01 checks that the live hook table runs `sync_companions` after the runtime policy enforcer under `before_update_after_submit`, and that the Quotation companions are `allow_on_submit`. test_02 inserts and submits a synthetic Quotation (2024-09-18 gives 1446-03-15, 2024-09-19 gives 1446-03-16), tampers with both companions after submit, saves, and checks that the values are recomputed in memory and in MariaDB while the Gregorian sources stay unchanged. Synthetic data only; a Quotation has no ledger or stock effect.
- `.github/workflows/tests.yml`: one comment line maps the new live-only test file (the "Unmapped test" guard needs it).
- infra/dev/docker/run_real_bench_ci.py: the CE-SEC-005 exec step also runs change_engine.tests.test_cmp_005_hijri_real_bench.
- infra/dev/docker/tests/test_ce_sec_005_real_bench_ci.py: ENGINE_TEST_FILES lists the new module, so the no-mocks, fail-closed and offline-skip checks cover it.

## Decisions
- The test lives in its own module, not in `test_ce_sec_005_real_bench.py`, because another PR edits that file.

## Tokens or cost
Unknown.

## Next step
- CMP-005 must be `doing` in docs/PLAN.md for this PR (task-trail gate). For what is left before CMP-005 can be marked `done`, see the PR description.
