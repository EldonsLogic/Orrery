# Session log: erp-039-bench-site-labels

Date: 2026-12-18
Author: partner
Tool and model: claude-code / Claude Sonnet 5.5
Plan IDs: ERP-039

## Summary
The real-bench runner and the 50-tenant load spike now pick the tenant id first and derive the bench site as its ADR-0099 1.2 label (`t_ce005_<run>` gives `t-ce005-<run>.localhost`, `t_load_001` gives `t-load-001.localhost`); the two functions that parsed a site name back into an id are gone (Q-311). Slice of ERP-039 only: the isolation suite (`run_isolation_suite.py`, ADR-0099 1.5 second bullet) is untouched, and the row is not closed.

## Files touched
- infra/dev/docker/run_real_bench_ci.py: `_tenant_id_for_site` replaced by `_site_for_tenant_id`; `_provision_site` takes the id and refuses a site that is not its label; new `tenant_id` argument and `--tenant-id` flag; `--site` is only checked against the id; all four sites (CE-SEC-005, ERP-014, ERP-015, BPL-027) are labels of ids chosen first.
- infra/dev/docker/run_50_tenant_load_spike.py: `tenant_id_for_site` replaced by `tenant_ids_for_count`, `site_for_tenant_id`, `tenant_id_map_for_count`; the template and clone steps take the id and refuse a site that is not its label.
- infra/dev/docker/tests/test_ce_sec_005_real_bench_ci.py, infra/dev/docker/tests/test_erp_002_load_spike.py: tests below.

## Where the task text was wrong
- The task lists four owned files, but `infra/dev/docker/tests/test_erp_031_real_bench_valuation.py` also pins the old site names (`s.split("-")[0]` equal to `ce005`, `erp014`, ..., and `startswith("bpl027-")`). Three of its tests fail on the new names. It is not owned here, so it was not edited; the three-line fix is in `pick5-3-test_erp_031.patch` (state dir) and was shown green on a scratch copy (64 tests, rc 0).
- `--site` could not stay meaningful: the run id is random, so no `--site` would ever equal the label of the default id. Added `--tenant-id` (default `t_ce005_<run>`); `--site` is optional and only checked.
- ADR-0099 1.5 cites `run_real_bench_ci.py:190`; the code had moved (now `_site_for_tenant_id`).
- Not changed: `.github/workflows/real-bench.yml` (no `--site`), `docs/architecture/fifty-tenant-load-spike-report.md` (describes a past run on `load-001`..`load-050`).

## Tests and results
Run with `python3 -m unittest` (pytest is not installed on this machine; the files are unittest-based and pytest collects them the same way):
- `test_ce_sec_005_real_bench_ci`, `test_erp_002_load_spike`, `test_erp_039_phase0_tenant_ids` (inside `infra/dev/docker/tests`): 33 tests OK.
- `test_erp_031_real_bench_valuation`: 3 failures with this diff alone (see above); OK with the patch on a scratch copy.
- `test_erp_046_real_bench_case` does not import here (pydantic too old: `field_validator`), unrelated and unchanged by this diff; not run.
- `check_docs.py` 0 errors (1 old warning in another log), `scan_secrets.py` 0 hits, `check_repo_hygiene.py` OK.
- Whole folder `infra/dev/docker/tests` compared on a scratch copy of HEAD against this diff: the only new failures are the three `test_erp_031` tests above (the one old failure, `test_erp_046_real_bench_case`, is the pydantic import problem). `test_erp_046` only calls the runner with defaults, as the passing orchestrator tests do.
- No live bench run.

## Mutation checks (scratch copy, files restored byte-identical)
10 guards removed one at a time; each made a new test fail: runner provisioning label check; runner `--site` mismatch check; empty `--tenant-id` silently defaulting (this one found a real bug in my first draft: `tenant_id or default`); site label built without the id rule; old `ce005-` form for the main site; spike template label check; spike clone label check; spike id rule; spike parse-back function reintroduced; clone given the wrong id. One extra guard (a prefix regex in the spike) was redundant with the id rule, so it was removed.

## Decisions
- None needed beyond the above; no ADR change (ADR-0099 1.2 and 1.5 already say this).

## Advisor calls
One, before done: it asked for the folder-wide comparison above and for the result to say the `test_erp_031` patch is needed. Done.

## Tokens or cost
Not measured.

## Next step
Apply `pick5-3-test_erp_031.patch` (or let the PR include that 3-line test edit with the owner's say-so), open the PR, review. Later slice: `isolation/run_isolation_suite.py` keeps its explicit prefix-twin names. Row ERP-039 is not fully done.

## Fix round 1 (review of head 9cec1df6 by Claude Fable 5.2; builder Claude Sonnet 5.5)
Correction to the text above (L1): `infra/dev/docker/tests/test_erp_031_real_bench_valuation.py` is already in the PR (3 lines, from the patch). "Files touched" omits it and "Next step" still says to apply the patch; both are out of date, and the PR body is corrected the same way.

- B1 (the `real-bench-tests` job failed, run 50297429839): four live classes mapped their own tenant id (`t_ce005_<tag>`, `t_bpl068_<tag>`, `t_erp046_<tag>`, `t_bpl027`) onto the bench site, which is now the default label of a different tenant id, so the resolver's CE-SEC-011 collision veto refused it (`invalid_request /site_map`). The veto is unchanged. Fix: the runner passes the id each site was made from (`CE_SEC_005_TENANT_ID` to the CE-SEC-005 suite, the BPL-068 class and the ERP-046 case, which share the first site; `BPL027_TENANT_ID` to the BPL-027 class) and the classes use it as the `site_map` key. `RealBenchTestCase._site_tenant_id` takes the env id, checks the site is its label, and fails closed under `CE_SEC_005_REAL_BENCH=1` when the variable is missing; the old per-class ids remain only as the fallback for a by-hand run. BPL-027 uses `os.environ.get("BPL027_TENANT_ID") or "t_bpl027"`.
- M1: `test_each_live_phase_gets_the_tenant_id_its_site_was_provisioned_with` (the id each live phase receives equals the id its site was provisioned with, and the site is its label); `test_the_live_classes_use_the_runner_tenant_id_as_their_site_map_key`; `test_the_live_tenant_id_helper_takes_the_runner_id_and_refuses_a_site_that_is_not_its_label`. With the runner env var renamed (mutation, restored) the first test fails for the CE-SEC-005 suite and the ERP-046 case.
- M2: no live bench run here (the job takes up to 110 minutes; the 20-minute limit does not allow it). CI runs `real-bench-tests` after the push. The live behaviour of the changed classes is therefore UNVERIFIED until that run is green. One thing to watch in it: the CE-SEC-005 test_04, the BPL-068 class and the ERP-046 case now all use the same tenant id on one site (before, three ids on one site); provisioning is an upsert of the site's state row and the ERP-046 case runs in its own process with an in-memory site record, so no clash is expected.
- L3: the "no parse-back" pins also reject `partition(".")` and `rsplit(` in the runner and the load spike.
- `test_erp_046_real_bench_case.py`: `_run_erp046_case` and `_run_bpl027_class` take the tenant id (required argument); the test calls updated and the case stub uses the real `_site_tenant_id`. This file does run here with a newer pydantic.
- L2: the `--site` help text already says it is only checked against the tenant id (no workflow passes `--site`); no change. L4 (cosmetic) and L5 (a long-lived dev stack with old `load-NNN.localhost` sites, UNVERIFIED, no code change) left for later.
- Left for later: the manual BPL-027 command in `apps/engine/change_engine/README.md:66` passes no tenant id and so keeps the old `t_bpl027` (fine on any site that is not `t-bpl027-*`); the README is not an owned path.
- Tests (`uvx --python 3.11 --with pytest --with "pydantic>=2" --with pyyaml --with jsonschema pytest`): whole `infra/dev/docker/tests` 150 passed, 3 skipped; plus `test_bpl_041_check_ready_refusals`, `test_bpl_027_fixture_real_adapter`, `test_bpl_068_real_bench`, `test_ce_sec_005_real_bench`: all pass offline (the live classes skip).
