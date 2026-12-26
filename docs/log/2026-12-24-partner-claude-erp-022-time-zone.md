# Session log: erp-022-time-zone

Date: 2026-12-24
Author: partner
Tool and model: claude (Claude Opus 5.5, implementation sub-agent of coordinator 259)
Plan IDs: ERP-022

## Summary
ERP-022 hand-timed run finding 2: `scripts/provision_tenant_site.py` wrote time zone, country, language and currency only to site_config.json; the engine reads System Settings (empty) and falls back to Asia/Kolkata. Provisioning now sets System Settings and refuses a site whose zone the engine does not read as its country's; existing sites get a reported repair.

## Files touched
- `scripts/provision_tenant_site.py`: new in-container program `REGIONAL_SETTINGS_PY` (step 5 of provisioning, after the site config holds `country_code`) sets System Settings `time_zone` and `country` from the site's `country_code`, and the language (outright on a new site, only where empty on an existing one), plus the global defaults the desk reads; reads back on a new connection through the engine's `get_system_timezone()`; refuses a System Settings country that disagrees with the site config or a site config country other than the one provisioned; on a site with postings System Settings are never changed and the refusal prints `field: old -> new`; defaults that only lag behind right System Settings are repaired on any site and reported. New mode `--regional-settings-only SITE` for existing sites and after company setup (which can rewrite System Settings).
- `tests/test_erp_003_tenant_provisioning.py`: 11 new tests (the country table matches the adapter's `COUNTRY_DEFAULTS`; provisioning order and fail-closed read-back; the program against a stand-in engine; the repair mode); test_07 call positions moved by one.

## Decisions
- Currency is not set in System Settings: the engine keeps the default currency on the company and Global Defaults written at company setup.
- A site with postings is refused, not repaired: a new zone changes what stored local times mean; a person decides.

## Tokens or cost
Unknown.

## Next step
ERP-022: run `--regional-settings-only` on the run's site (owned by the Local testing thread) and decide its repair, since it has postings.

## Round 1 fixes (#1029 review: M1 to M3, L1 to L5)
- M1: the regional step counts held records, not only ledger rows: Communication, Email Queue, Version, Scheduled Job Log, GL Entry, Stock Ledger Entry, Employee Checkin and rows of any state in every submittable doctype; every such table that exists is counted, whatever the (cached) app list says. Left out: Error, Activity and Access Log, Route History (engine and session logs, pruned), and records that are not submittable (Event, ToDo, Comment, Task, Issue): a site holding only those is not refused, a known gap. A new site holds none of the counted rows: read at frappe v15.131.0 (a local engine image; the pin is v15.126.0): installs run with `in_install` set, which writes no Version; new-site leaves the scheduler off; no install hook of frappe, erpnext, hrms or change_engine inserts a counted row or a submittable document. Not measured on a bench: UNVERIFIED.
- M2: tables come from `get_tables(cached=False)`; a missing table of an installed app, or an app list without frappe, is a refusal.
- M3: `--country` has no default and is required with `--tenant-id`, refused before anything runs; `TenantConfig.country` has no default either (the test calls in test_erp_003 and test_erp_009 now pass it). Callers checked with `git grep`: the tests, the runbook and the isolation suite already pass it; `infra/dev/docker/provision_tenant.sh` still defaults to SA (`${2:-SA}`) and is outside this task's paths: named for the founders, not changed.
- L1: a site that holds records is not changed at all, defaults included. L2: there an empty language alone neither refuses nor is filled; a site without records still gets an empty language filled.
- L3: help text of `--regional-settings-only` says to run it with the scheduler paused and no one signed in, and that after company setup it usually only checks (setup leaves records).
- L4: once `bench new-site` succeeded, a later failure writes the credentials file (0600) and the error names it and the two repair modes.
- L5: a `TenantConfig.time_zone` other than the country's is refused.
- Tests: test_erp_003 50 pass (7 new, one replaced); 18 fail against the round-0 script. test_erp_009 32 pass; infra/dev/docker/tests ERP-039 and ERP-031 113 pass. scan_secrets, check_repo_hygiene, check_docs OK. Author Claude Opus 5.5; one advisor call, whose six points were all applied.
- M3, the last caller (Claude Opus 5.6, coordinator 262): `infra/dev/docker/provision_tenant.sh` put SA in when no country was named; it now refuses and says so. test_erp_003 runs it without a country and with an empty one: 50 pass, red on the old wrapper.

## Fix round 2 (#1029 line-by-line findings: items 10, 9, 13, 4, 16, 17)
- Correction (item 17): the round 1 line above that says "the pin is v15.126.0" is wrong; `docs/architecture/engine-version-policy.md` pins frappe v15.131.0, the version that was read.
- Item 10: step 5 also gives every user whose own zone is empty or `Asia/Kolkata` the country's zone, in `tabUser` and in the user's own default row (read at v15.131.0: `user.py:840-842`, `user.py:247-248`, `boot.py:51`, `boot.py:446-450`, `datetime.js:19-42`: a user's zone converts what the user sees and types, relabels no stored time), in the same commit; Administrator is read back on the new connection. On a site with records whose System Settings and defaults are right, only the users are repaired; otherwise nothing is written, users included.
- Item 13: the two repair modes are advised only after a failure of step 4 or 5; after an earlier one: remove the site and start again. A credentials file that cannot be written no longer hides the first error.
- Item 4: every run that is not refused clears the cache and reads back on a new connection, also when nothing changed.
- Item 16: tests for the cache clear, the `lang` default and the new connection; the stand-in now keeps uncommitted writes visible to its own connection only.
- Item 9: the run sheet is a shared path, not the partner's lane: the text is handed to the coordinator, not written here.
- Real run (Compose project `erp022c264`, removed after): new sites for AE and EG made by the program: not refused, System Settings, the engine's zone, both users and their default rows on the country's zone (Administrator started on `Asia/Kolkata`). ERPNext's `setup_complete`, as the ERP-021 proof calls it, writes no zone (read: `erpnext/setup/setup_wizard/setup_wizard.py:78-82`, `operations/defaults_setup.py:26-28`); in the run, handed the right zone or an empty one, the zone stayed right, and `--regional-settings-only` exited 0 with 8 Version rows present. A later one-clause change to the Administrator read-back ran in the stand-in only.
- Tests: test_erp_003 53 pass (172 subtests); nine mutations, each red. test_erp_009 113 pass; the other callers 146 pass (38 skipped); infra/dev/docker/tests erp_031, erp_039, sec_004 40 pass. Author Claude Opus 5.5, two advisor calls.
