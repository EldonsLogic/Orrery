# Session log: erp-022-session-lows

Date: 2026-12-25
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author model Claude Opus 5.5; committed by the coordinator, Claude Opus 5.6)
Plan IDs: ERP-022

## Summary
The open Lows of the last reads of #1052 (Eldon's side items 7 and 8, our fix-check's Lows). The earlier content of #1052 moved into #1047; this PR now holds only these. Done: a relative sites folder is made absolute once, when the backend is built (Eldon 7); on the real engine a site folder without its `site_config.json` is a refusal, and only a folder that is provably not there is "not found" (Eldon 8; a failure to look is a refusal too); tests for a failed look-up of another tenant's copy during provisioning and for "." and ".." refused by the name check itself; the provisioning refusal's log line names its run book case; a run book case for a database that holds another tenant's copy; a test for the "no name anywhere" guard. Shown red with the rule removed (one at a time, file restored after each): no `abspath`; no folder check; `os.path.exists` for `lstat`; the look-up error swallowed; no "."/".." check; no `expected is None`; no empty-name check. Regression checks, not shown red: a first setup, an empty settings file.

## Files touched
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`: `sites_path` absolute in `__init__`; `_site_dir` and `_site_folder_absent` (name check shared with `_site_db_name`); `site_missing` on the engine path needs the folder absent; log line and comments.
- `apps/engine/change_engine/change_engine/tests/test_erp_022_site_session.py`: seven new tests, one more bad-file subtest (an empty file).
- `apps/engine/change_engine/change_engine/tests/test_erp_022_site_state_read.py`: docstring states the new rule.
- `docs/runbooks/adapter-recovery-required.md`: case "another tenant's copy in the site's database".

## Who sees a different answer
Only `load_site_state` reads `site_missing`. A tenant with no operation-store row whose site folder exists without its settings file now gets a retryable `engine_unavailable` from every operation (the dispatch hydrates the site first) and from the test probes, instead of `tenant_not_found` (KeyError for the probes). `provision_site` before: took its idempotency key, the engine's init refused, the key was released; now refused before the key is taken. The copy repair swallows either. The simulator path is unchanged (it has no folders). A first setup of a new company still works (tested).

## Decisions
- None new; ADR-0157 unchanged (its rule 1 already makes a missing file a refusal).

## Tokens or cost
Unknown.

## Next step
ERP-022: a real-bench CI test of ADR-0157; the residual a copied or linked settings file outside provisioning (ADR-0073 1.6).
