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
