# Session log: erp-039-tenant-id-rule

Date: 2026-12-10
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder child of the partner's coordinator), advisor Opus 5.5 (2 calls)
Plan IDs: ERP-039

## Summary
Provisioning and the ERP-009 record event emitter now take one tenant id rule from one file. It is the Q-311 answer as ADR-0099 item 1 writes it: `t_` then lowercase letters, digits and `_`, 5 to 63 characters, no trailing `_`, and no engine name in it. An id one side accepts the other accepts. An id one side refuses the other refuses.

## Files touched
- `apps/engine/change_engine/change_engine/tenant_id.py` (new): the rule. It uses the standard library only, so the host script can load it by path.
  - `is_valid_tenant_id` checks for a str, does a full match of the strict pattern and refuses engine names.
  - `site_label` swaps `_` for `-`.
  - It sits in the engine app, in the partner lane, because the emitter runs inside the site and can only import from the app. It sits at the package top level because `adapter/__init__` pulls in the engine.
- `apps/engine/change_engine/change_engine/adapter/record_events.py`: the envelope check and the site-config check both call the shared rule and keep the `platform` refusal. The old `[A-Za-z0-9_]{1,64}` pattern is removed. It accepted uppercase and ids without `t_`. The broad pattern that looks for other tenants' ids inside record data is unchanged, because a wider net catches more.
- `scripts/provision_tenant_site.py`: loads the rule file by path, and fails at import if the file is missing.
  - It no longer lower-cases the id, which silently remapped mixed-case ids. Anything outside the rule is now refused as given.
  - The default site is `<id with _ as ->.localhost`. `--site-name` is unchanged.
- `apps/engine/change_engine/change_engine/tests/test_erp_003_tenant_provisioning.py`: fixture ids moved to the `t_` form. The refusal table is rewritten, and a new test checks that valid ids are stored unchanged with the right default site.
- `apps/engine/change_engine/change_engine/tests/test_erp_009_record_events.py`, three new tests:
  - Provisioning, the emitter's envelope check and its site-config check give the same verdict on 35 ids. The ids cover valid ones, old forms only one side accepted, empty, too long, uppercase, whitespace and control characters, path, SQL and separator input, Unicode lookalikes, engine names and non-str values.
  - Both sides load the rule from the same file.
  - One provisioned id goes from site config through a record write to a published event that passes validation.

## Tests run
- `python3 -m unittest .../test_erp_003_tenant_provisioning.py`: 19 OK.
- `pytest .../test_erp_009_record_events.py` (CI dependencies): 92 passed.
- `infra/dev/docker/tests/test_erp_031_real_bench_valuation.py` and `test_sec_004_live_helpers.py`: OK.
- `provision_tenant.sh` dry run:
  - `t_doha_traders` gives `t-doha-traders.localhost`.
  - `T_DOHA` and `sec004-tenant-a` are refused.

## Decisions
- No new ADR. ADR-0099 item 1 (Proposed) already decides this. It must be Accepted before merge.
- Founder order (2026-12-07): ERP-039 lands after #575.

## Tokens or cost
Unknown.

## Next step
These must land in the same PR. They are outside this session's paths:
- `infra/dev/docker/isolation/run_isolation_suite.py:43-46` and `isolation/README.md:25-26`: the SEC-004 live suite still uses `sec004-tenant-*` ids, which provisioning now refuses. Rename them to `t_sec004_tenant_*` and keep the prefix twin as an explicit site name.
- `docs/runbooks/erp-022-golden-path-run-sheet.md:20` still tells people to use hyphen ids.

Follow-ups:
- `adapter/frappe_backend.py:73` and `api/endpoints.py:2294` have the strict pattern but no engine-name refusal. So `t_frappe_co` passes them and is refused by provisioning and the emitter. That fails closed, but they should import the shared module, best in the same PR (partner lane).
- The CI `engine` path filter does not include `scripts/`, so a provisioning-only change would skip the agreement test.
- The contracts keep the looser pattern until Eldon's next contract version.
