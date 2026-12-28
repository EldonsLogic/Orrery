# Session log: erp-022-setup-leftovers

Date: 2026-12-25
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (code); committed by the coordinator (Claude Opus 5.6)
Plan IDs: ERP-022

## Summary
Goal (from the brief): "setting up a company never goes on when the saved state of its site could not be read, and the run sheet and messages tell the operator what to do." Done for points A to D below. Stacked on #1029 (branch cut from its head bbaf5f7a).

- A. `load_site_state` now returns None only when the site does not exist (the engine's `IncorrectSitePath`, read in the image `frappe/__init__.py:354`, frappe v15.129.2) or holds no row. Every other error is a retryable `engine_unavailable` refusal, so `provision_site` never takes an existing site for a new one; an unreadable copy is refused too. The simulator raises the same "site does not exist" error.
- B. The run sheet gets the `timezone` key for company setup (step 1) and a `--regional-settings-only` step after the ledger step (step 4), with the notes that a user who chose `Asia/Kolkata` is changed too and that `--dry-run` is refused. The `--help` text says it too (re-review N1).
- C. Without `--credentials-file`, a failure after the site exists names the site, says it exists and what to do. The password is never printed.
- D. Tests for a user with a chosen zone and an `Asia/Kolkata` default row, and for a second user whose zone or default row write is lost (re-review N2, breakages A and E).

## Callers of load_site_state
- `_get_or_hydrate_site` (engine.py:627): the refusal goes up as `engine_unavailable`, retryable. Its callers: `_dispatch` (every operation, before the permission check and before any operation key is taken: nothing written), and the test hooks `set_site_state`, `data_probe`, `plan_evidence`, `auth_probe`, `action_probe` (they raise the refusal where they raised `KeyError`).
- `_repair_state_copy` (engine.py:504): catches it and skips the write; before, a failed read went on to rewrite the copy blind.

## Files touched
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: `_site_session` marks a missing site; `load_site_state` refuses every other error.
- apps/engine/change_engine/change_engine/adapter/simulated_frappe.py: `SimulatedIncorrectSitePath`.
- apps/engine/change_engine/change_engine/tests/test_erp_022_site_state_read.py: new, point A.
- apps/engine/change_engine/change_engine/tests/test_erp_003_tenant_provisioning.py: points C and D.
- scripts/provision_tenant_site.py: point C message, N1 help sentence.
- docs/runbooks/erp-022-golden-path-run-sheet.md: point B.
- .github/workflows/tests.yml: the new test file, one line.
- apps/engine/change_engine/change_engine/tests/test_erp_012_frappe_adapter.py: no engine -> site_status refused (engine_unavailable); nothing half-provisioned still checked (coordinator 267 allowed this one assertion).

## Decisions
- A missing database (1049) is refused, not taken as a new site: a new tenant's site is made whole by the setup script or not at all.
- Session restore after a failed init or connect is left as it was: moving it broke 91 tests in files outside this slice (they read the simulator outside a session). It stays open on ERP-022 for the next slice (RULES 53).

## Tokens or cost
Unknown.

## Next step
ERP-022, next slice: `_site_session` on a real engine. After a failed init or connect the runtime stays bound to that site, and the engine's `init` returns early once initialised (frappe/__init__.py:202). A later read can then run in another tenant's database, read "new" and let provision_site write there. High (tenancy). Fix: destroy() after a failed switch (real engine only), and refuse when the bound site is not the one asked for; test with an engine-like fake. Then the bench check of the run sheet steps.
