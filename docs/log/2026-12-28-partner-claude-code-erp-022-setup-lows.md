# Session log: erp-022-setup-lows

Date: 2026-12-28
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation sub-agent of the coordinator)
Plan IDs: ERP-022

## Summary
Closes the four Lows of Eldon's review of PR #1130 (review 6530812409): the rules move no longer refuses two harmless layouts, a timeout in the setup script asks to check that the step's program has ended before anything is finished or removed, the run book's part-made site case reads marks instead of history, and the founders' rule on moving rules into another company's database is stated as a rule.

## Files touched
- `apps/engine/change_engine/change_engine/guarded_apply/policy_store.py`: a root-owned `lost+found` the bench user may not read, and a link that resolves to this site's own folder (same device and inode, only while this site's folder is a real folder), no longer count as another site; every other unreadable folder, a link to another folder and a link to nothing still refuse. The docstring says why no sign in the database can show a live company elsewhere on this database (Low 4) and that the run book's rule carries it.
- `scripts/provision_tenant_site.py`: a timeout is its own error kind (same text); after a later step times out, every advice (finish or remove) is preceded by a read-only command that counts the processes naming the site in the engine container of the script's compose project (or on this computer without one) and must print 0. A failure that is no timeout keeps its text.
- `docs/runbooks/adapter-recovery-required.md`: case "the setup script stopped", step 3 reads the marks a run leaves (settings keys, System Settings country, setup complete, sign-in, posted documents, adapter rows) and says to stop when an earlier finished run cannot be ruled out; the "still running" fact covers every step and records only a count; step 4 has the timeout check; case "another tenant's copy", step 6 states the founders' rule with its two sources and says the system does not enforce it yet.
- Tests: `test_erp_022_policy_site_rekey.py`, `test_erp_003_tenant_provisioning.py`.
- After the first read of this pull request (review PASS, three new Lows): the counter ignores upper and lower case, so a site name typed by hand in mixed case no longer prints 0 while a step runs; the message marks the end of the printed command in words, not with a dot; the run book says to copy the name; a test holds the run book and the script to the same counter.

## Decisions
- Recorded, not taken here: both founders said rules move into a database that holds another company's data only when both say yes (Eldon 2026-12-28 in review 6530812409 of PR #1130; the partner 2026-12-27 in PR #950). It is a written instruction; the code does not enforce it.
- An old site id that is a link to this site's own folder still refuses (requests under that name may still read the old id's rows).

## Tokens or cost
Unknown.

## Next step
ERP-022: the timeout check was run against a real local engine container only in its read-only form, not after a real timed-out step. Still open for Eldon, not built: noticing a rule that is lost or comes back after a restore, and a list of live companies kept outside the sites folder.
