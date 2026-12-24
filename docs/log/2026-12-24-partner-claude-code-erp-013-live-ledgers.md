# Session log: erp-013-live-ledgers

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder; advisor calls: 2)
Plan IDs: ERP-013

## Summary
ERP-013 slice B2 (stacked on #952). The live opening import closes every gap that waits on nobody. Live use stays switched off (`LIVE_POSTING_ALLOWED = False`). What is left is packaging, the endpoint, roles (B3) and the runs at size (C). Bench: 14 of 14 passed on our own project with the existing pinned image (frappe 15.131.0, erpnext 15.129.2, MariaDB 11.4).

## Files touched
Paths are under apps/engine/change_engine/change_engine/.
- importer/live_check.py (new): read-only checks against the engine's own ledgers:
  - repost rows with no voucher number for the opening's item and warehouse pairs (erpnext `stock_controller.py:2057-2068`, `:2569-2601`);
  - the payment ledger per party and account;
  - openings entered by hand, drafts included.
- importer/live_post.py: runs both checks before the commit. Every refusal names list, row and field, or says which of them the engine did not give. The trial balance compare names the rows of the accounts that differ.
- importer/live.py:
  - engine refusals carry `not_named`;
  - the audit's prior value is read from the engine document in the same transaction (every field an update may write, account type and parents included);
  - an update writes only the fields it gives or clears. Before, site defaults were written again over a group, territory, type or parent set by hand, and an emptied field stayed in the engine;
  - search entries are queued only after the commit.
- importer/live_store.py:
  - the store version is checked at construction;
  - `disable_global_search` is set on a copy of the request configuration for the transaction only;
  - `IMP-OPENING-MANUAL` for openings entered by hand, read only.
- importer/live_schema.py: a `ce_import_meta` table holds the layout and key-rule versions. Only an empty store gets them.
- importer/errors.py: two new codes, the "not named" sentences and the preview note. The Arabic is not yet reviewed by a native reader.
- importer/validation.py: `name_routes` gives a preview note for lines written by a name that a coded record also carries (Eldon #941 Low 3). The note is in the result only, never in the plan.
- importer/engine.py: a posting refusal in a claim in parts gives the part and its own row.
- importer/README.md: the live section now matches the code.
- tests/test_erp_013_live_ledgers.py (new, offline).
- tests/test_erp_013_live_adapter.py: the stand-in now has a payment ledger, repost rows and the version row, and its filters follow the SQL. Expectations were updated for `not_named` and `IMP-OPENING-MANUAL`.
- tests/test_erp_013_live_bench.py: tests 09 to 14.
- .github/workflows/tests.yml: the ERP-013 step names the new offline file.

## Tests
- Offline: the 12 ERP-013 files of the CI step plus the bench file gave 875 passed, 14 skipped (the bench tests offline).
- Breaks: 31 one-line breaks in scratch copies, one at a time, all caught. B28 to B30 (update writes defaults again, account prior from our record, cleared field not cleared) were caught by the update and account audit tests. B5 was redone with the company filter and its value both dropped, and test_delinked_and_other_vouchers_payment_rows_never_count caught it. Three of them (B2 Completed status counted, B4 delinked rows counted, B5 company filter off) at first survived because the stand-in filtered in Python. Once the stand-in followed the SQL they were caught by:
  - B2: test_a_repost_row_…[Completed-False]
  - B4: test_delinked_and_other_vouchers_payment_rows_never_count
  - B5: test_a_repost_row_…[Completed-False] (a side effect)
- Each of the other breaks was caught by the test named for its item: repost, payment ledger, not_named, docname where, trial balance rows, message text, prior value, audit, clear, search flag, configuration restore, after-commit, search on refusal, hand check, drafts, Opening Entry type, order, name routes, part pointer (preview and posting), version check, stamping, key-rule drift, repost pair map.

## Bench (project erp013b2, image sec004-w86p2-engine; evidence in the coordinator folder, c242-ERP-013-sB2-bench.log)
- 01 to 08: as before. The RQ queue was 133 before and 133 after; the lock wait was 4.58 s.
- 09: a stock receipt dated after the opening, then the opening. Result: `IMP-STOCK-LATER` at Stock row 1, `item_based_reposting` is 1, and the repost rows rolled back too.
- 10: row 2's receivable booked on row 1's party. The ledger per account passed; the payment ledger refused with `IMP-RECONCILE` at AR rows [1, 2], field amount. The correct opening then applied, with open amounts 10 and 20.
- 11:
  - A refused opening with a new customer: the search queue stayed at 2317 and 2317, and nothing was findable after `sync_global_search`.
  - A refused master-only batch (the first customer already saved): nothing stayed and nothing was findable.
  - An applied master-only batch: findable after the commit.
  - The job queues stayed at 133 throughout.
- 12: a draft opening invoice entered by hand gave `IMP-OPENING-MANUAL`. The draft is still a draft.
- 13: after a hand edit of `tax_id`, the audit's prior value shows the hand value. A customer group set by hand, never given by the import, stays. A later empty cell cleared the engine's tax id. An account moved by hand: the audit shows the hand parent, and the import's own parent ("Equity") is written again.
- 14: Latin `E13MC1` and Cyrillic `E13MС1` gave two customers. Account names "E13M Cash" and "e13m cash" gave `IMP-DUPLICATE` at row 2 from the engine, and neither account stayed. Two customers with one name under two codes, confirmed by the owner (Eldon 38), gave `IMP-DUPLICATE` at Customer row 2, field customer_name (the site-wide check), and nothing stayed. Two items with one name applied. The contradiction with the offline store is reported, not changed.
- Final run: 14 of 14. It mounted the worktree's code; only the README text differed. The stack, volumes, network, image tag and scratch copies were removed. Earlier runs: a first start failed on an offline-install flag of mine, so that stack was removed and the run repeated. A second full run (14 of 14) came before the update fix and the additions to tests 13 and 14.

## Decisions
- None. Open questions and contradictions are in the coordinator's result file.

## Tokens or cost
Unknown.

## Next step
ERP-013 B3: packaging of services/, the endpoint, roles after ADR-0039, and the bench file in run_real_bench_ci.py. Then C (ERP-041, runs at size). Due dates per row wait for the accountant.

## Fix round 1 of #967 (review c245, Claude Sonnet 5.5; fixer Claude Opus 5.5)
- M1: an update writes only what the file changes against the last import, or clears (`live.py` `_changes`). A field changed by hand since, that the file changes too, is refused at apply with `IMP-HAND-CHANGED`, list, row and field (`_hand_changed`); the preview cannot see the engine, so it is not shown there. The caller's write right is checked before the document is read. The audit's value after takes the engine's value for every field the file did not write (`_audit_after`). Nothing to write: no save, nothing queued for search.
- M2: account type, stock flag and company only on insert.
- M3: the stock ledger of the stock reconciliation is read back per item and warehouse (`live_check.check_stock_ledger`): one row per approved pair, quantity after = qty, value and value difference = amount; missing, doubled or stray rows refused. Engine source read in the pinned image (erpnext 15.129.2): `stock_reconciliation.py:978-979`, `stock_ledger.py:186`, `:220-244`, `:1415-1428`, `:1449-1468`, `:1517-1531`.
- Race: the claim's hand-opening reads are locking reads (`FOR UPDATE`) in the posting's own transaction. Not proven on the engine; still counted open. Invoices and stock reconciliations have no index on `company` at the pins.
- L1 cleared warehouse parent cleared. L2 message reworded (status options read: `repost_item_valuation.json:81`, no "Resumed"). L3 answered in text. L4 stays the founders' card.
- L5: tests for the nine survivors; the SQL filters run against in-memory SQLite. 31 one-line breaks of the changed code, each caught (bytecode off).
- Tests: the 12 ERP-013 CI files plus the bench file: 917 passed, 14 skipped. Bench not run after the fix (another builder's stack was up).
- After the second advisor call: the IMP-HAND-CHANGED message gives the way out that works (same value in the books and the file); the README says the lock orders a hand opening after ours, it does not refuse it; no two-connection bench test exists.

## Merge of #952 and card J (coordinator 247; fixer Claude Opus 5.5)
- Merged `erp-013-live-adapter` at dd2dfabb (#952 with CMP-046 from main). One conflict: the ERP-013 pytest line in tests.yml, both lists kept. `test_erp_013_uae_opening.py` (from #952) now expects what B2 does on purpose: the `ce_import_meta` table and its version stamps at install, and `not_named: ["field"]` on IMP-WRITE. Each assertion is still exact.
- Card J (partner, 2026-12-24 11:38Z, "J. A": the offline check refuses one customer name under two codes even when the owner confirmed it) was not built. It contradicts the answer recorded in Q-556 (Eldon, #941, 09:08Z: such twins are allowed once the owner confirmed them). The founders settle it.
- Found on the way (erpnext 15.129.2, frappe 15.131.0): for customers the live refusal is our own check (`live.py:255-259`, `SITE_WIDE`), not an engine rule; the engine names a second customer with one name "<name> - 1" (`customer.py:129-140`; bench test 05 shows it, and shows the match ignores case: "e13e shared buyer - 1"). For suppliers named by supplier name the engine itself refuses a second one (`supplier.py:108-111` sets the name with no fallback). The database is made with `utf8mb4_unicode_ci` (`frappe/database/db_manager.py:28`, `mariadb/schema.py:61`): case-insensitive; accents and Arabic marks from that source only, not shown on the bench.
- Tests: the 12 ERP-013 CI files plus `test_erp_013_uae_opening.py`: 925 passed (339 + 383 + 203). CMP-046 tests: 151 passed. check_docs 0 errors (1 old warning), scan_secrets 0, check_repo_hygiene OK, check_engine_app_imports OK.
- Bench on the merged tree (own compose project erp013c247, existing image sec004-w86p2-engine; frappe 15.131.0, erpnext 15.129.2, hrms 15.64.8; `CE_SEC_005_REAL_BENCH=1`): 14 of 14 passed, 0 skipped, in 156 s. Test 01 read the stock ledger back (quantity after 3, value and difference 100.00). Test 13 kept the hand values (tax id, customer group, account parent) and cleared an emptied field. Test 14 as before: one customer name under two codes gave `IMP-DUPLICATE` at Customer row 2, field customer_name. A first start could not load the test module (my run did not set the components path), so that stack was removed and the run repeated. The stack, volumes, network and image tag were removed.
