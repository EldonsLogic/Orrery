# Session log: erp-039-fix-erp034-tests

Date: 2026-12-16
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation sub-agent); advisor calls: 2
Plan IDs: ERP-039

## Summary
Main's `python-tests` went red when ERP-039 (one shared tenant id rule) merged; two ERP-034 weekly-review tests used
site tenant ids the rule correctly refuses. Fixed the test fixtures; the rule and the ERP-034 code are unchanged.

## What broke
On main from merge 44a4a8a3 (ERP-039) onward, two tests in
`apps/engine/change_engine/change_engine/tests/test_erp_034_self_approval_review.py` failed:
- `test_scheduled_entry_reports_only_the_site_tenant`
- `test_scheduled_entry_fails_closed[conf3-None-journal not found]`
Both raised `RuntimeError: Site tenant is missing or invalid for the event stream`.

## Root cause
- ERP-034's weekly entry `deliver_scheduled_reviews` (`guarded_apply/self_approval_review.py:108`) reads the site
  tenant through `_site_tenant` (`adapter/record_events.py:312-317`).
- ERP-039 changed `_site_tenant` to the shared rule `is_valid_tenant_id` (`tenant_id.py:14`, ADR-0099 item 1.1:
  `t_` prefix, lowercase, 5-63 characters). The old check accepted `[A-Za-z0-9_]{1,64}`.
- The ERP-034 tests put `tenant_a` / `tenant_b` in the fake site config. These ids have no `t_` prefix, so the
  rule refuses them. That refusal is correct.
- Merge-order conflict: the scheduled-entry tests came in with commit bd1caafb6 (#705, merged to main
  2026-12-11). The ERP-039 branch (#656) was based on main at e506dbdcd (2026-12-09), so its CI never ran these
  tests, and #705's CI never had the new rule. Each PR was green on its own.
- Production is not affected: the site `tenant_id` is written by `scripts/provision_tenant_site.py`, which checks
  it against the same rule before writing (line 251).

## Fix
Test fixtures only, in `test_erp_034_self_approval_review.py`:
- Scheduled-entry tests use `t_tenant_a` / `t_tenant_b` (config, journal records and assertion).
- `test_scheduled_entry_skips_a_site_without_a_journal` uses `t_tenant_a`, so it cannot later fail for the wrong
  reason.
- Added one `test_scheduled_entry_fails_closed` case: site config `tenant_id = "tenant_a"` must be refused with a
  tenant error, which shows the weekly review inherits ERP-039's refusal.
- The journal-level tests that use `tenant-a` were left alone: they test the store, not the site rule.

## Tests (temporary venv outside the repo, CI's engine deps, CHANGE_ENGINE_ENV unset)
- ERP-034 file: before 2 failed, 35 passed; after 38 passed.
- CI step ERP-023/029/033/034: 277 passed.
- ERP-039: `test_erp_003_tenant_provisioning.py` (unittest, as CI) 20 tests OK; `test_erp_009_record_events.py`
  113 passed.
- Full engine test dir: before 2 failed, 2237 passed, 118 skipped, 1 error; after 2240 passed, 118 skipped,
  1 error. No new failures. The one error is `test_bpl_068_real_bench.py` failing to import `frappe` (needs a real
  bench), the same before and after.
- `python3 scripts/check_repo_hygiene.py`: OK.

## Files touched
- `apps/engine/change_engine/change_engine/tests/test_erp_034_self_approval_review.py`: tenant id fixtures, one
  refusal case.
- `docs/log/2026-12-16-partner-claude-code-erp-039-fix-erp034-tests.md`: this log.

## Decisions
- None. The ERP-039 rule was not changed.

## Follow-up noted (not fixed, outside this task's paths)
- UNVERIFIED: some dev-bench harnesses derive `tenant_id` from site names, and the result may not meet the rule.
  `infra/dev/docker/run_50_tenant_load_spike.py:315` uses the site label (dashes, no `t_`), and
  `infra/dev/docker/run_real_bench_ci.py:209-210` could produce a trailing `_` or more than 63 characters. These are
  dev tools, not production provisioning. With them, the event stream and weekly review would fail closed.
- A dev bench provisioned before ERP-039 with an old-style id now fails closed too. That is the rule working as
  intended.

## Tokens or cost
Unknown.

## Next step
Open a Tier 2 PR for this fix (ERP-039) so main's `python-tests` goes green; then triage the dev-harness follow-up.
