# Session log: erp-039-dev-harness-tenant-ids

Date: 2026-12-16
Author: partner
Tool and model: claude-code, Claude Sonnet 5.5 (implementation sub-agent)
Plan IDs: ERP-039

## Summary
The three dev-harness scripts now build only tenant ids that the ERP-039 rule (`is_valid_tenant_id`) accepts. This
follows the review of PR #755. On 2026-12-16 the partner chose "2. B": fix the dev-harness tenant ids now in a new
small PR.

## Files touched
- infra/dev/docker/run_50_tenant_load_spike.py: new `tenant_id_for_site` (`load-001.localhost` -> `t_load_001`, was
  `load-001`, always refused); used for the template site and the clones.
- infra/dev/docker/run_real_bench_ci.py: new `_tenant_id_for_site`; a `--site` that gives an invalid id is refused
  with a clear error before any stack work. The silent cut to 64 characters is gone. Default site names give the same
  ids as before, and `real-bench.yml` passes no `--site`.
- infra/dev/docker/run_phase0_proofs.py: the two proof sites now get `t_p0a_<tag>` and `t_p0b_<tag>` as tenant ids.
- infra/dev/docker/tests/test_erp_002_load_spike.py: two tests (the helper and its two call sites);
  test_ce_sec_005_real_bench_ci.py: one test.
- infra/dev/docker/tests/test_erp_039_phase0_tenant_ids.py: new, tests the phase-0 ids.

## Decisions
- Refuse rather than derive a substitute id for an unusable `--site`: simpler, and no caller in the repo passes one.
- Both scripts use the rule as `provision_tenant_site.py` loads it, so there is no second copy.

## Checks
- OK: test_erp_002_load_spike (12), test_ce_sec_005_real_bench_ci (11), test_erp_031_real_bench_valuation (31),
  test_inf_015_redis_auth (18), test_inf_015_redis_hardening (16), test_erp_020_headless_compose (9).
- One-off, not committed: with `compose_exec` mocked, the template and all 199 clone calls received valid ids; 2000
  generated names per default real-bench site prefix all gave valid ids.
- `check_no_engine_imports.py` OK.
- Not run: a live bench or load spike (Docker).
- Advisor calls: 1, before finishing.

## Tokens or cost
Unknown.

## Next step
Review and merge the PR (ERP-039). Spike site names still do not follow the ADR-0099 1.2 label form (`load-001`, not
`t-load-001`), and the real-bench runner's do not either (`ce005-...` with `t_ce005_...`). This PR makes the ids valid and
does not change site naming, so it does not by itself close the runner reconciliation in ADR-0099 1.5.
Found, not changed: `infra/dev/docker/run_phase0_proofs.py:175-176` passes `p0-tenant-a-<tag>` and `p0-tenant-b-<tag>`
as tenant ids, which the rule refuses (outside this task's paths).
Follow-up, same day (implementation sub-agent): the `run_phase0_proofs.py` finding above is fixed. It now passes `t_p0a_<tag>` and `t_p0b_<tag>`, which the rule accepts; site names are unchanged. New test `infra/dev/docker/tests/test_erp_039_phase0_tenant_ids.py`. Not run: a live bench (Docker).
Fix round 1: reviewer Claude Fable 5.2 (round 1, APPROVE), fixed by Claude Sonnet 5.5: Medium 1 (new test for the two load-spike call sites, shown to fail on the old call-site code) and Low 3 (this summary and file list). The call-site check is now committed; test_erp_002_load_spike is 13 OK.
