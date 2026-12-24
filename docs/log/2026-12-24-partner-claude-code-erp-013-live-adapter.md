# Session log: erp-013-live-adapter

Date: 2026-12-24
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: ERP-013

## Summary
ERP-013 slice B. `ImportBackend` now has a second implementation inside the engine site, and it is switched off. It posts one approved opening in one database transaction through the engine's own documents. All six bench tests passed on a pinned bench of my own. The bench also showed that 10,000 invoice rows cannot fit in one transaction or in one web request. That needs a founder decision; nothing was lowered or split.

## Files touched
- apps/engine/change_engine/change_engine/importer/live.py (new): `FrappeImportBackend`. It holds the switch (`LIVE_POSTING_ALLOWED = False`), the identity taken from the trusted session only and bound to the site's own tenant id, masters as engine documents with the user's own rights, and the mapping of engine refusals to ours.
- importer/live_post.py (new): posts the opening and checks the ledger before the commit.
- importer/live_store.py (new): the state store on the site database and the one transaction (lock, commit guard, rollback).
- importer/live_schema.py (new): the `ce_import_*` tables and the lock row. It imports nothing from the importer.
- importer/__init__.py: names now load lazily (PEP 562). Without this, the install hook needs `services/`, which the engine image does not ship. The bench proved it: `bench new-site` failed with `No module named 'services'`.
- hooks.py: `ensure_tables` in `after_install` and in a new `after_migrate`.
- tests/test_erp_013_live_adapter.py (new, offline, 33 tests); tests/test_erp_013_live_bench.py (new, bench, 6 tests).
- importer/README.md: new section on the live adapter. .github/workflows/tests.yml: the ERP-013 step names the new offline file.

## Pinned engine source (frappe 15.131.0, erpnext 15.129.2, image frappe/erpnext@sha256:b0f7ac10…)
- Commits and queues:
  - journal_entry.py:191-195 queues a journal entry over 100 lines; stock_reconciliation.py:1326-1338 queues a reconciliation over 100 items.
  - opening_invoice_creation_tool.py:247-294 enqueues from 50 rows and commits.
  - stock_ledger.py:503 and :1232 and accounts/utils.py:1665 commit, but only in repost jobs.
  - stock_controller.py:2037-2066 creates a repost entry only for later stock or repeated queue items.
  - database.py:443-445 commits mid-transaction when `auto_commit_on_many_writes` is set.
  - database.py:451-457 raises on DDL after writes.
  - background_jobs.py:155-170 runs an after-commit enqueue as a callback on `db.after_commit`.
  - global_search.py:416-419 pushes a search entry to Redis before the commit. This is not a ledger row; it stays after a rollback (named, not fixed).
- More than 100 lines in the foreground: `doc._submit()`. The queued job runs the same thing (submission_queue.py:100, `getattr(doc, "_submit")()`). It goes through `save()`, which checks the user's write right and the submit transition (document.py:526, :1068).
- The lock: `SELECT … FOR UPDATE` on our own lock row is the first statement after a rollback with nothing pending, so the read view is fresh. Journal and claim reads inside the transaction also lock.

## Bench (compose project erp013sb, image sec004-w86p2-engine tagged; frappe 15.131.0, erpnext 15.129.2, hrms 15.64.8; MariaDB 11.4)
- test_01: one opening posted and the ledger equals the trial balance.
  - 2 sales invoices, 1 purchase invoice, 1 stock reconciliation and 1 journal entry; 108 writes.
  - Per-account ledger equal to the trial balance; the temporary account is 0.
  - RQ queue length 163 before and 163 after.
  - The engine kept the derived rate: 3 units for 100.00 stored as rate 33.333333333 and amount 100.000000000 (the 9 price decimals of D20 hold on this bench).
  - A retry answers already_applied and nothing posts twice.
- test_02: a 102-line journal entry and a 101-item reconciliation posted in the foreground (1,133 writes). No submission-queue row and no queued job.
- test_03: a refusal after invoices were already inserted. The answer was IMP-RECONCILE at Stock row 1, field account. After it: no invoice, no ledger row and no opening claim; the failure is recorded.
- test_04: two threads started together at a barrier, and the first held its commit for 3 s. Lock waits were 0.00 s and 4.24 s. One answered applied and the other already_applied; one invoice.
- test_05: a customer made by hand, then imported with other capitals. The engine itself makes a silent twin named `e13e shared buyer - 1` (customer.py:129-136; shown, then rolled back). The adapter refuses with IMP-DUPLICATE at Customer row 1, field customer_name, and the site keeps one customer.
- test_06: a set of two parts was staged, previewed and posted (2 invoices and 1 journal entry); a retry answered already_applied.
- Writes and time per document (20 of each, rolled back): sales invoice 27 writes and 0.34 s; purchase invoice 21 writes and 0.33 s; customer 3 writes and 0.02 s; item 6 writes and 0.02 s.
- Run 1: 4 errors. Masters were refused with IMP-REFERENCE, field customer_group, because the site has no default groups. The adapter is right to refuse; the test now sets the defaults. Run 2: 4 of 4 passed. After the advisor's review I added the site's tenant binding, the party check, the wait proof and the parts test, and recreated the site. Run 3 failed in setup (a fresh site has no groups before the first company). Run 4: 6 of 6 passed.

## Limit found (the brief's stop condition, nothing lowered or split)
- database.py:70 caps one transaction at 200,000 writes. 10,000 invoice rows at 27 writes is about 270,000, so the engine raises and everything rolls back. The most is about 7,000 receivable and payable rows; that is estimated, not run.
- entrypoint.sh:104 runs gunicorn with `--timeout=120`. At 0.34 s per invoice, about 350 invoices fit in one web request.
- MariaDB `innodb_lock_wait_timeout` is not set in my.cnf (default 50 s, UNVERIFIED on the image). A second caller waiting longer than that gets IMP-WRITE; it never posts twice.
- The engine's naming series rows are read `FOR UPDATE` (naming.py:396 and :459). While an opening runs, every other invoice or journal on the site that uses the same series waits, and fails after the lock timeout.

## Breaks (one scratch copy, each check broken once; all 32 caught)
M1 switch on, M2 env check: test_live_posting_is_switched_off_by_default. M3: test_identity_is_the_signed_in_user_only_and_never_maps_roles. M4 to M9 (auto commit, pending writes, in_import, in_test, in_patch, nesting): test_transaction_refuses_a_start_… with the matching case. M10 lock row, M27 journal lock: test_transaction_locks_first_and_commits_once. M11: test_a_commit_in_the_middle_…. M12: test_a_failed_rollback_…. M13: test_a_background_job_…. M14, M15: test_engine_messages_and_held_lines_…. M16: test_state_rows_take_their_times_…. M17: test_record_failure_runs_in_its_own_transaction. M18: test_tables_are_made_at_install_and_migrate_only. M19, M20: test_an_engine_refusal_names_list_and_row_…. M21: test_an_item_the_importer_did_not_make_…. M22: test_a_missing_link_names_the_field. M23: test_journal_lines_leave_control_accounts_…. M24: test_the_ledger_must_equal_…. M25: test_one_invoice_per_row_…. M26: test_the_install_hook_imports_without_the_discovery_package. M28 (temporary offset sign) survived at first; I added test_payables_above_the_other_controls_give_a_credit_offset, which then caught it. M29 site tenant: test_a_session_for_another_tenant_than_the_site_gets_nothing. M30 parties site-wide, M21: test_a_site_wide_master_…. M11, M31 (the guard re-registers itself; it survived at first, then the test commits twice), M32 guard intact: test_a_swallowed_commit_refusal_or_an_engine_rollback_still_stops_the_commit. Not broken on the bench: the ledger compare, the stock account check, the lock under real concurrency, and the repost and queue checks.

## Hook fix (coordinator 238)
- scripts/check_engine_app_imports.py refused the commit (ADR-0080 point 2: no engine import outside tests and proofs). `live_post._warehouse_account` no longer imports the engine. It reads the warehouse's stock account through frappe only, in the order of the pinned `get_warehouse_account` (erpnext/stock/__init__.py:78-106): the warehouse's own account, then the nearest warehouse of the company that holds it and has an account, then the company's default inventory account. The engine's last guess, the company's only stock account (:102-107), is not taken: the answer is then none, and the stock line is refused (IMP-RECONCILE, field account).
- importer/__init__.py: the loader line carries the documented `validated-loader` marker; its target comes only from the fixed `_EXPORTS` table.
- Tests: an offline test for each step and the refusal (4 breaks, all caught by test_the_warehouse_account_follows_the_engines_order_and_refuses_a_guess). The bench test test_07 compares our answer with the engine's own function for an own account, a default and a nearest parent, and checks the refusal without a default.

## Decisions
- None taken. The 10,000-row limit is a founder question (result file, decision card).

## Tokens or cost
Unknown.

## Next step
ERP-013 slice B2 (the payment ledger per party, a field for every engine refusal, the tests of parts on the bench), B3 (packaging `services/` for the engine, the endpoint), then C (ERP-041 bench evidence at size), after the founders answer on the 10,000-row limit.

## Fix round 1 (coordinator 239, review c238 of d3bf7177; Claude Opus 5.5)
- H1: tests.yml lists the bench file as bench-only, so python-tests passes its path check again; no CI job runs the bench file (run_real_bench_ci.py is the next step, not this PR's file).
- M1: a before-rollback watcher spoils the transaction and puts the guard back; the guard re-arms it (commit empties the rollback queues, database.py:1188-1193). The opening row is read again before the commit, in case of a server-side deadlock. Pinned frappe: 28 engine rollbacks among 31 `rollback(` hits outside tests, patches and commands, none in insert, save or submit.
- M2: after a commit error, our batch row read in a new transaction decides: applied, IMP-WRITE, or IMP-RECOVERY (not known).
- H2, M5: new offline tests through `post_opening`, on a stand-in that filters the ledger by company, type and number. L1 GL read by type, number and company; L2 the switch moved to LiveStateStore; L4 a quantity finer than the engine's precision gives IMP-NUMBER at its row, field qty. M3, M4, L3 are written in the README.
- Eldon's #941 Lows 1 and 2: NFKC wording; test for two empty item names.
- Text corrections: the bench has 7 tests at d3bf7177, not 6; the RQ queue was 133 before and after, as the bench output says (163 above was wrong); `_submit` is frappe's submit (document.py:1253-1255), and the queued job is at submission_queue.py:95.
- Tests: ERP-013 CI-step files plus the bench file: 833 passed, 8 skipped. 25 code breaks in a scratch copy, all caught, each by an assertion: watcher, re-arm, guard re-arm, depth 0, opening re-read, read-back (booked, unreadable, no batch, plan), switch in base and before import, compare, repost, submission queue, company and type filter, stock account, _submit, qty and no precision, B8, B9, B2, B12, empty name.
- Bench (project erp013fx, image sec004-w86p2-engine, the same pins): 8 of 8 passed, test_08 included; queue lengths equal around every opening posted or refused. Bench breaks: compare off, queue check off and the voucher filter off each made test_08 fail by an assertion (each on its own site); with the queue check off the run answered IMP-WRITE and booked nothing (0 sales invoices after), a true answer.
