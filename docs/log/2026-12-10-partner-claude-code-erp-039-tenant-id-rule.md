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

## Round 2 (builder child, Claude Opus 5.5, advisor Opus 5.5: 2 calls)
The "Next step" items above are done in this round, except the live suite dispatch (the coordinator runs it on the PR head).

### Files touched
- `adapter/frappe_backend.py`: the runtime backend now takes the shared rule. `FrappeSiteResolver` uses `is_valid_tenant_id` for `site_map` keys, `resolve()` and the `tenant_of()` candidate. `tenant_of()` uses the same check as `resolve()`, so it returns None for `t-frappe-co.localhost` and does not raise. The `site_map` collision guard keeps the grammar-only regex, now built from `TENANT_ID_PATTERN`, because narrowing it would refuse less.
- `api/endpoints.py`: `_tenant_of_site` uses `is_valid_tenant_id`. `has_other_tenant_identity` keeps the grammar-only regex, also built from `TENANT_ID_PATTERN`, because it is a wider net for foreign identities. The pattern is now written once, in `tenant_id.py`.
- `tests/test_erp_009_record_events.py`:
  - The agreement table has three more columns on the same 35 ids: backend `resolve()`, backend `site_map` keys, and site to tenant mapping (backend `tenant_of`, and endpoints `_tenant_of_site` with and without the resolver).
  - New tests:
    - Sites named for refused ids map to no tenant and never raise.
    - The two wider guards still use the grammar: the collision guard is checked by `site_map`, and the identity guard by an adapter whose audit table holds `t_frappe_co`. A mutation check confirmed that narrowing that guard fails this test.
    - The backend and the endpoints use the same function and pattern as the rule file.
- `infra/dev/docker/isolation/run_isolation_suite.py` and `isolation/README.md`: the SEC-004 live suite ids are now `t_sec004_tenant_a`, `t_sec004_tenant_b` and `t_sec004_tenant_t`. Default sites are `t-sec004-tenant-a.localhost` and `t-sec004-tenant-b.localhost`. The prefix twin stays an explicit site, `t-sec004-tenant-a.localhost.sa`, which is still A's site plus `.sa`.
- `docs/runbooks/erp-022-golden-path-run-sheet.md`: the tenant id step now gives the rule and the example `t_golden_trading` (site `t-golden-trading.localhost`).

### Tests run
- `pytest test_erp_009_record_events.py` (CI dependencies): 100 passed.
- `pytest` on the 14 engine test files that use the resolver or the endpoint site mapping: 513 passed, 10 skipped. One test needed `.` on `PYTHONPATH`, as in CI.
- `unittest test_erp_003_tenant_provisioning.py`: OK.
- `python3 -m unittest discover -s tests` in `infra/dev/docker`: 126 run, OK, 10 skipped.
- Provisioning dry runs: `t_sec004_tenant_a` and `t_sec004_tenant_b` give `t-sec004-tenant-*.localhost`. The twin with its explicit site is accepted. `sec004-tenant-a` is refused.
- `check_repo_hygiene.py` OK. `check_docs.py`: 0 errors, plus 1 warning that was already there. `check_no_engine_imports.py` OK.

Behaviour change to review: a site whose label maps to a refused id (for example `t-frappe-co.localhost`) now has its host name as its identity, not `t_frappe_co`. It is still one identity per site. Provisioning cannot create such a site.

Follow-up (not changed): `_tenant_of_site` without a resolver ignores the domain. The whitelisted endpoints build the adapter without one. So a site `t-x.localhost.sa` takes the identity `t_x`, which shares lock names with `t-x.localhost` on the same database server. It does not share data.

Cross-lane: none. Every path is in the partner lane or shared.

## Round 3 (builder child, Claude Opus 5.5, advisor Opus 5.5: 2 calls)
This round fixes the round 2 Medium finding (RULES 53, fix it in this PR). Without a site resolver, the endpoints mapped any `<label>.<anything>` site to a tenant. So the prefix twin `t-sec004-tenant-a.localhost.sa` took tenant A's identity `t_sec004_tenant_a`, and with it A's lock names (R-032).

### Files touched
- `api/endpoints.py`: the `_tenant_of_site` fallback (no resolver) now maps a site only when its name is exactly `site_label(id) + ".localhost"`. That is the backend's default site and the one provisioning creates. Anything else returns no tenant: another domain, a suffix, a trailing dot, or other case. The new constant `_DEFAULT_SITE_DOMAIN` is `"localhost"`.
  - The twin's identity is now its own host name. Tenant A's id is refused on the twin as `site_mismatch`, no alias is read, and its lock keys differ from A's.
  - The `_unmapped_site_refusal` docstring no longer says that a host such as `t-beta.other.test` reads as `t_beta` without a resolver.
  - Passing a resolver at every endpoint was rejected. `_unmapped_site_refusal` skips its foreign-identity check whenever an adapter has a resolver, so that route would have switched the check off.
- `tests/test_erp_009_record_events.py`: two new tests.
  - A table of ten sites checks that the no-resolver fallback equals `FrappeSiteResolver().tenant_of`, and that the constant equals the backend default domain.
  - A behavioural test on the twin.
  - A mutation check, putting back the domain-blind fallback, fails 6 of the new cases.
- `tests/test_ce_sec_016_revert_hardening.py:566`: the fixture `HOST` changes from `t-alpha.example.test` to `t-alpha.localhost`. This is the only line that changed, and every assertion is unchanged. That test needs a real tenant site, and `example.test` is no longer one without a resolver.

### Tests run
- `pytest test_erp_009_record_events.py`: 111 passed.
- `pytest -n auto` on the 18 engine test files that use the resolver or the endpoint site mapping: 674 passed, 10 skipped.
- `unittest test_erp_003_tenant_provisioning.py`: OK.
- `check_repo_hygiene.py` OK. `check_docs.py`: 0 errors, plus 1 warning that was already there. `check_no_engine_imports.py` OK.

Stale text (not changed, outside this round's paths): the docstring at `test_ce_sec_011_review_fixes.py:264` still says the host "reads as `t_beta`". The test still passes, because `has_other_tenant_identity` refuses the host-name identity.

Cross-lane: none.

## Round 4 (builder child, Claude Opus 5.5, advisor Opus 5.5: 2 calls)
This round fixes findings from the RULES 42 security review (reviewer Claude Fable 5.2, verdict APPROVE, RULES 42 PASS).
- M1 (RULES 53, fixed here): `scripts/provision_tenant_site.py` now refuses an explicit `--site-name` that is another tenant's default site, so `--tenant-id t_beta --site-name t-alpha.localhost` (and `T-Alpha.LOCALHOST`, `t-al-pha.localhost`) fails closed before any bench call. It is the same check as the backend `site_map` guard (CE-SEC-011), on the grammar alone. The tenant's own default site, other domains and the `localhost.sa` twin are still accepted. New test `test_03b` in `test_erp_003_tenant_provisioning.py`; with the check disabled, its 7 refusal cases fail.
- L2: `t_alpha.localhost` and `t-al_pha.localhost` added to the no-resolver site table in `test_erp_009_record_events.py`. Both map to no tenant, probed first.
- L4: the stale docstring at `test_ce_sec_011_review_fixes.py:264` is corrected (docstring only).
- L1 deferred: PR #655 edits `infra/dev/docker/run_real_bench_ci.py`. L3: no change, as the reviewer asked.
- Tests: the four related engine test files, 202 passed. `check_repo_hygiene.py` OK; `check_lanes.py` from the merge base OK.
