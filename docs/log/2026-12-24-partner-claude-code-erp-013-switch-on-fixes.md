# Session log: erp-013-switch-on-fixes

Date: 2026-12-24
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (fixer; advisor calls: 2)
Plan IDs: ERP-013

## Summary
ERP-013, the slice after #952 and #967: every Medium Eldon left on #952 for "the next slice" (M1 to M4, N1) and eight of his nine Lows (Low 7 is a decision, written as a proposal; Low 9 "Then" has one item left), plus the #967 points that fit (his M1 to M5, Lows 1, 2, 5), so the live opening import has no open Medium before switch-on. Live use stays switched off (`LIVE_POSTING_ALLOWED = False`).

## The brief this was built from (ADR-0031 condition 4, Eldon #967 Low 6)
- Role: fixer, Tier 3 (ledger and tenancy). Work on the ERP-013 importer files only; never touch the engine.
- Goal: Eldon's #952 points M1 to M4 and N1 closed, each with a test that fails without the fix; the engine-dependent ones run on a real bench.
- M1: a quantity with more than 2 decimals refused in the preview (row, field qty); live posting keeps min(field precision, site float precision or 2).
- M2: income or expense accounts in the trial balance refused before anything is submitted, with list, rows and field. The mid-year question stays open.
- M3: engine refusals kept for the operator in one escaped line in a log file of our own (batch, list, rows, engine error), never in the owner's answer, never rolled back.
- M4: the second of two confirmed customers with one name let in (Q-556, both founders); suppliers stay refused; a rename by file onto a held name refused; texts that still called it an open question corrected.
- N1 and #967 M2: hand-change check compares with what the books held after our last write (item without a name, the engine's own spelling).
- Lows: Eldon's nine on #952 (Low 7 is a decision: proposal written, no code). #967: M1, M3, M5 and Lows only if the change stays under about 600 lines without tests; the rest named as next slice.
- Never: weaken a check or a test; compute, round or repair a figure (the engine computes, we compare and refuse); switch live use on; per-client code.

## Files touched
Paths are under apps/engine/change_engine/change_engine/.
- importer/validation.py: quantity above 2 decimals (IMP-NUMBER, qty), stock value 0 (IMP-STOCK-ZERO), batch id over 140 (IMP-LIMIT).
- importer/live_post.py: balance-sheet check before submit; no taxes added on opening invoices; stock document at 00:00:00; quantity places from the engine; sums in 128 digits.
- importer/live_check.py: `check_balance_sheet_accounts` (IMP-OPENING-PNL); draft opening Stock and Payment Entries hold the company; held stock gets IMP-STOCK-HELD.
- importer/live.py: operator log (own rotating file in the site's logs folder); confirmed customer twins; rename check; our customer code on the card; values kept after our write (`engine_json`); IMP-STORED-DIFFERENT; IMP-BUSY; IMP-TEMPORARY-ACCOUNT.
- importer/live_schema.py: store layout 2 (records keep `engine_json`). importer/live_store.py: no lock row, no import.
- importer/engine.py: hands the owner's confirmed names to the live store before writing (`begin_batch`).
- importer/errors.py: six new codes in English and Arabic; IMP-STOCK-LATER reworded.
- importer/upstream.py: docstring only (Q-556 answered); the brief names this file.
- importer/README.md: all of the above, operator log (where, who reads, rotation), Low 7 proposal, open points.
- tests/test_erp_013_live_switch_on.py (new) and updated ERP-013 tests; .github/workflows/tests.yml names the new file.

## Tests
- All 13 ERP-013 CI files plus the new one: 1003 passed, 15 bench-only skipped.
- Breakage: 39 rules taken out one at a time in one scratch copy; 38 caught by a named test (listed in the PR). Not caught: Low 9 "row numbers from 0" (meaning unclear, next slice).
- check_engine_app_imports OK, check_repo_hygiene OK, check_docs 0 errors (1 old warning), scan_secrets 0.

## Bench
Own compose project erp013c256, existing pinned image (frappe 15.131.0, erpnext 15.129.2, hrms 15.64.8), `CE_SEC_005_REAL_BENCH=1`: 15 of 15 passed, 0 skipped, in 169 s.
- 01: stock document dated 2026-01-01 at 00:00:00; the stock ledger read back (after 3, value and difference 100).
- 14: confirmed customer twins applied; supplier twins refused (IMP-DUPLICATE, Supplier row 2, supplier_name); a third same name and a rename onto a held name refused.
- 15: site float precision empty, field precision 3, so 2 places: 12.345 refused (IMP-NUMBER); an account under Direct Income refused (IMP-OPENING-PNL) with nothing posted; an engine refusal (DuplicateEntryError) wrote one line to the site's operator log; a tag in an item name refused (IMP-STORED-DIFFERENT); a group in the engine's own spelling then changed by file applied; customer twins with open amounts 10 and 20 on separate parties.
- A first start loaded no test (the run left `components` off the path); that stack was removed and the run repeated on a fresh one. Stack, volumes, network and image tag removed after both.

## Decisions
- New log file, not an append to the #967 log: #967 is merged and logs are append-only.
- Our customer code goes in the customer's own details field (`customer_details`), no new field.
- Low 7 (stored part sources): proposal in the README, no code; founders decide.

## Tokens or cost
Unknown.

## Next step
ERP-013: Low 9 "row numbers from 0"; #967 Low 3 (preview note when the account was filled in) and Low 4 (re-stamp an empty stamped store); bench cases for draft opening entries and held stock; founders on Low 7 and the mid-year question.

## After Eldon's side's read of #1024 (fix round 1, coordinator 263)
Author Claude Opus 5.5 (same model as the PR). Points: Eldon M1, our Medium (item 10), our three Lows with the addition of Eldon's side to IMP-BUSY, and L1 to L5 of the same read. That read was made by a model for Eldon's side; Eldon has not read this change line by line himself (corrected 2026-12-26, #950 comment 8101961713). "#1024 Eldon M1" and "#1024 Eldon L1" to "L5" in this change name points of that read.
- M1: each record keeps the document's `creation` in `engine_json` (read back after the insert); compared at every use: a locking read at an update and at every opening line; equal names compare name and `creation` of every holder (a plain read). Renamed, deleted or replaced: `IMP-RECORD-CHANGED` with list, row, field. A record kept without it is refused, never filled in.
- Item 10: `ensure_tables` brings an empty unstamped store or a store of layout 1 to layout 2 once (stamp read behind the lock row, column added, stamp and column read again behind the lock row, stamp last).
- IMP-BUSY: lock waits mapped in `transaction()`; a failure row that waits too keeps the first answer and writes an operator-log line.
- L1 texts (quantity, batch number, stock, income and expense, "الميزانية العمومية"; held stock now says take the line out and correct the trial balance, as no corrected line passes while the warehouse holds stock); L2 `IMP-TEMPORARY-LINE`; L3 five tests; L4 and L5 in the README ("Still open", one list of 11 points).
- New test file `test_erp_013_live_eldon_1024.py` (57 tests, added to tests.yml). 25 rules broken one at a time in a scratch copy: all 25 red.
- Tests offline: 1057 passed, 15 skipped (bench-only). The bench was not run.
