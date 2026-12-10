# Session log: bpl-046-real-bench-phase

Date: 2026-12-10
Author: partner
Tool and model: claude-code / Claude Sonnet 5.5 (builder sub-agent), advisor Opus 5.5
Plan IDs: BPL-046

## Summary
Added the BPL-027 bench-class phase to the real-bench runner on current main, ported from the closed PR #381 branch. The live run on the pinned bench, which is the row's done condition, has not been made and is still owed.

## Task trail
- Builder (Claude Sonnet 5.5), brief from the coordinator thread. No git writes beyond creating branch `bpl-046-real-bench-phase` from origin/main (f77bc546).
- Ported from `origin/bpl-046-real-bench-class`: the phase, the shared pass/fail judge, the runner tests. Left out: the index-sync commits and engine fix (already on main through the #381 split) and unrelated commits.
- The old branch's `docs/brand` mounts were not ported: the brand tools are now vendored in `services/blueprint/tokens/vendor`. Checked offline by compiling the fixture (raw, apply-ready, unmapped-built-in variants) from a copy holding only `services/blueprint`, `contracts` and the engine app.
- Phase limits total 6090 s (was 4890 s), so the job timeout went from 90 to 110 minutes, keeping 510 s of headroom. The test's cap moved from 90 to 110 minutes with it.
- Tests: `python3 -m unittest discover -s infra/dev/docker/tests`: 132 run before, 141 after, OK, 10 skipped both times. The new tests failed before the runner change. With no Docker daemon the four runner test files pass (75 tests; they need only the docker CLI); 9 other tests in that folder need a daemon, on untouched main too.
- Repo checks: hygiene, docs, plan independence, engine imports: pass.

## Files touched
- infra/dev/docker/run_real_bench_ci.py: new last phase (install compiler pins, fresh `bpl027-*` site, in-container class run with `REQUIRE_BPL027_LIVE=1`; failure, skip or fewer than 10 tests fails); the BPL-027 compose file is layered on every compose command.
- infra/dev/docker/docker-compose.bpl027-test.yml: one comment line.
- infra/dev/docker/README.md: section on the new phase.
- infra/dev/docker/tests/test_erp_031_real_bench_valuation.py, test_ce_sec_005_real_bench_ci.py, test_inf_015_redis_auth.py: new and updated runner tests.
- .github/workflows/real-bench.yml: job timeout only.

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
- BPL-046: run real-bench CI (or a local bench) on this branch. Do not merge until every test in the class passes, `test_05` included; a failing class turns real-bench CI red on every engine PR. The two defects from the old bench run have a fix on main (BPL-033 slice 1, #402), not yet proven on a live bench; the BPL-033 row is still open.
- Follow-up outside this task's scope: `real-bench.yml` path filters do not include `services/blueprint/**` or `contracts/**`, so a change there does not run the class until the weekly run.
- The 600 s class limit and the 120 s install limit are not measured on a passing run.
- `apps/engine/change_engine/README.md` (BPL-027 section) still installs only `jsonschema` by hand; not edited (engine path).

## Result on CI (added 2026-12-10, coordinator 117, advisor Opus 5.5)
- Real-bench CI on head 24385b3f (run 48448580396, job 148818612431, about 11 min 32 s) passed all four phases: CE-SEC-005 suite 27 tests OK, ERP-014 7 OK, ERP-015 10 OK, BPL-027 class 10 ran, 10 passed, 0 skipped, `test_05_readback_entities_and_fields` ok, on the synthetic site `bpl027-9b032f1a.localhost`.
- The job log does not print `REQUIRE_BPL027_LIVE` or the pip install; `run_real_bench_ci.py` sets `REQUIRE_BPL027_LIVE=1` for the class and installs the `services/blueprint/requirements.txt` pins (jsonschema among them) in the phase, and no test skipped.
- The row's done condition is met: BPL-046 flipped doing to done in this PR. The BPL-033 row stays open; this run does not close it.
