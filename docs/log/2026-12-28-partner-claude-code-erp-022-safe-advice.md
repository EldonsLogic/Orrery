# Session log: erp-022-safe-advice

Date: 2026-12-28
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation sub-agent of the coordinator)
Plan IDs: ERP-022

## Summary
Advice that can never lead a person to delete a live company: the setup script looks before it creates and refuses an existing site folder or database, and says why removal is safe only where this run made the site. It also closes the open Lows of the site-session review and the rules-move review (log words, run book text, missing tests, a check of whose database the rules move runs in, quoted rule ids, the operator's last screen line).

## Files touched
- `scripts/provision_tenant_site.py`: a look before creating (site folder, a dangling link included, and the database, on the engine's host and root login); a refusal before anything is made; no removal advice after a failed or lost engine setup; every later removal advice says why it is safe and when it stops being so.
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`: the "sites folder unavailable" log line no longer says every site is refused.
- `apps/engine/change_engine/change_engine/guarded_apply/policy_store.py`: the rules move refuses an old site still on this bench whose settings file names this same database; an operator entry point that ends with the refusal instead of an unrelated `NameError`; rule ids quoted; the stored-rules log line says to check whose database it is first and names the run book case.
- `docs/runbooks/adapter-recovery-required.md`: true symptom text, a fuller list of live companies, a new case for a setup that stopped, stop the company's other calls, no rules move in that database while that case is open.
- Fix round 1 after the first read (F1 to F4, F6 to F8): the rules move also refuses when any other site folder on the bench has a settings file naming this database, or one it cannot read (bounded, names the folder, no file text in a message); the removal advice of a site this run made says how (the check that prints only the database name, then `bench drop-site`, folder and database together); the run book says how a part-made site a failed first setup left is proved to hold no company and cleared, and to stop and ask the founders when the proof is not complete; "only a site you made yourself on the dev bench" in `apps/engine/change_engine/README.md`, `docs/runbooks/erp-022-golden-path-run-sheet.md` and `infra/dev/docker/README.md`; two missing tests of the rules move.
- Tests: `test_erp_003_tenant_provisioning.py`, `test_erp_022_site_session.py`, `test_erp_022_policy_site_rekey.py`.

## Decisions
- No decision taken. Proposed by this pull request, not decided: a rules move into a database that holds another company's state copy waits until both founders decide, also the move into a new tenant that ADR-0155 makes the command for; the command does not enforce it (run book adapter-recovery-required, case: another tenant's copy, step 6). It is a question to both founders in the pull request.
- Two questions stay with Eldon and were not built: noticing a lost or returned rule after a restore, and a list of live companies kept outside the sites folder.

## Tokens or cost
Unknown.

## Next step
ERP-022: the look before creating has run only against a stand-in. The pull request's real-bench job does not run the setup script or its look (it makes its sites with its own command); only the weekly or manual SEC-004 live isolation workflow runs the script on a real engine, and it has not run on this branch. A same check of another tenant's copy in `persist_site_state` and the site read is proposed, not built.
