# Session log: erp-022-setup-messages

Date: 2026-12-25
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author model Claude Opus 5.5; committed by the coordinator, Claude Opus 5.6)
Plan IDs: ERP-022

## Summary
The next slice on top of #1052: the Lows of Eldon's read (findings 1 to 6) and of our fix-check (N1, N2, three untested claims). Main point: a failed `bench new-site` no longer says "remove it and start again". The pinned engine (frappe v15.131.0) writes the new site's `site_config.json` before it finds that the database exists, and the database name comes from the tenant id, so a folder left by a failed run can name a live company's database; `bench drop-site --force` on it drops that database. Every new-site failure, and every later failure after the site was made (where the script said "remove the site and start again" or "or remove it"), now says "Remove nothing"; the repair modes stay advised where they were. A new run book case is named; the text for "database already exists" and "site already exists" says a company's data may be there. Both output streams are searched; nothing from them is quoted in the advice; the shown engine text is still redacted.

## Files touched
- `scripts/provision_tenant_site.py`: `new_site_failure_advice` (safe default), used for a non-zero exit and for a timeout or failed start of new-site; the later-failure texts say remove nothing (no new command).
- `apps/engine/change_engine/change_engine/tests/test_erp_003_tenant_provisioning.py`: two tests that pinned "remove the site and start again" now pin the new words.
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`: wording only (log line, docstring, comment): "no site is taken as new"; the folder check covers a sites folder that goes missing or empty while the engine runs, not a volume missing at engine start.
- `apps/engine/change_engine/change_engine/tests/test_erp_022_site_session.py`: 12 new tests; the old message test replaced (it pinned the old text).
- `docs/runbooks/adapter-recovery-required.md`: sites-folder case symptom and live list (state copy table too; an empty or short list proves nothing); new case "setup run stopped while making the site".
- `docs/decisions/ADR-0157-one-site-per-engine-process-at-a-time.md` line 18 (Proposed): same wording fix.

## Decisions
- None new; no rule of ADR-0157 changed.

## Tokens or cost
Unknown.

## Next step
ERP-022: a real-bench CI test of ADR-0157; the copied or linked settings file outside provisioning (ADR-0073 1.6); a half-built database still reads as "not found".

## Fix round 1 (round 1 review: seven Lows and nits)
- Script: the safe text also names `--no-backup`, `new-site --force` and `reinstall`; the two repair texts end with it and the run book case; new-site advice says generated passwords were not kept; a decode error or Ctrl-C during new-site gets the safe text (exit 1, was 2 or none); the engine text is shown from both streams.
- Run book: setup-run case words made true (which messages name what, the other dropping commands, the only allowed next step); README re-run tip marked test project only. Tests pin the safe texts whole; open founder question on removing a half-made site is in the coordinator's result file.
