# Session log: erp-022-site-session-fix1

Date: 2026-12-25
Author: partner
Tool and model: claude-code / claude-opus-5-5 (author model Claude Opus 5.5; committed by the coordinator, Claude Opus 5.6)
Plan IDs: ERP-022

## Summary
Fix round 1 of #1052 (stacked on #1047). Goal: the expected database of a site comes from the site's own record, never from the binding being checked, and the small points of both reviews on this path are closed. Done: a session on the real engine now needs three names to agree before the call runs (the asked site's own `site_config.json` `db_name`, read fresh; the bound config's `db_name`; the connected database). A failed forced init that leaves the new site's name with the old site's connection is refused (shown red without the fix). Also: a failed clean-up is logged with the error class only, one provisioning per site at a time (a named lock), tests for the three lines nobody pinned, ADR-0157 brought in line with the code, the run sheet's three sentences, the provisioning script's advice, and a runbook case for a damaged state copy.

## Files touched
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`: `_engine_site_session` checks the site file's `db_name` (`_site_db_name`); `_unbind` logs; `_provision_lock` around `provision_tenant_site`; docstring and the "does not exist" comment corrected.
- `apps/engine/change_engine/change_engine/tests/test_erp_022_site_session.py`, `test_erp_022_site_state_read.py`: the fake reads a temporary sites folder; new tests for M1 (incl. a bound config that differs from the file), a bad site file, a name outside the folder, L-b, L-e, L-h and the provisioning script's L4 messages.
- `docs/decisions/ADR-0157-one-site-per-engine-process-at-a-time.md` (Proposed): M1, L-c, L-d, L-e, L-f, L-g.
- `docs/runbooks/erp-022-golden-path-run-sheet.md`: Eldon 6, 7; #1047 review L3.
- `docs/runbooks/adapter-recovery-required.md`: one new section (Eldon 3).
- `scripts/provision_tenant_site.py`: #1047 review L4 messages.

## Addition: Eldon's side, 2026-12-24 23:38Z on #1052
- Item 3 (= M1) and item 11 (= the runbook section) were already closed above.
- Item 8: provisioning refuses a database whose state table holds another tenant's copy, before any default or copy is written; internal log line without the other tenant's name.
- Items 9, 12: tests for the Blueprint id and history comparison, the clearing of a half-made binding, the simulator's site check and "missing" only before the call starts; each shown red with its rule removed.
- Item 5: one engine session per process at a time (a re-entrant lock, 30 s wait, retryable refusal), with a test.
- Item 14: ADR-0157 records Eldon's side's yes on his general word; the partner's yes and Eldon's own read are open.

## Bench run
Throwaway containers (image frappe/erpnext:v15.129.2, frappe 15.131.0; one frappe-only site; removed with their network and volumes): an unbound session persists and loads and leaves the process unbound; a session in a process bound to the same site reuses its connection; after a real failed forced `init` of a missing site (site name B, config A's), sessions for B without and with a B `site_config.json` are refused, no row for B in A's database, A's caller still bound. Not covered: `provision_tenant_site` and its lock on a real engine, the live real-bench classes.

## Decisions
- ADR-0157 (Proposed) amended in this PR; no new decision.

## Correction to an earlier log
- `docs/log/2026-12-25-partner-claude-code-erp-022-setup-leftovers.md` (Summary, item A) names "frappe v15.129.2". The engine source read there is frappe v15.131.0 (the pin); v15.129.2 is the accounting app's image tag. (Eldon's item 14 on #1047.)

## Tokens or cost
Unknown.

## Next step
ERP-022: a real-bench CI test of ADR-0157 (owner of `run_real_bench_ci.py`); CI's real-bench job green at the new head; Eldon's word on the `recovery_required` wording (contract 5.6).
