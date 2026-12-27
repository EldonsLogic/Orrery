# Session log: erp-013-before-switch-on

Date: 2026-12-24
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (author; advisor calls: 2); committed by the coordinator (Claude Opus 5.6)
Plan IDs: ERP-013

## Summary
ERP-013, stacked on #1024: Eldon's second-read points N1 to N4 fixed in code with a test each, N5 answered here, our fix-check's three Lows and #967 Eldon Low 3 fixed, and the README list "Before `LIVE_POSTING_ALLOWED` may change" brought up to date. The import stays off (`LIVE_POSTING_ALLOWED = False`).

## The brief of #1024 fix round 1 (coordinator 263), quoted for ADR-0031 condition 4 (#1024 Eldon N5)
- Role: the author's model (Claude Opus 5.5); task type tax (ledger posting), two advisor calls.
- Goal: "an import can never write onto a record another person made after ours was removed, and a store of the old layout is brought forward instead of refused for good."
- Done means: "M1, item 10 (our Medium), our three Lows with his addition to IMP-BUSY (the failure row that waits for the same lock: both waits), and his L1 to L5 are fixed, each code change with a test that is red without it."
  (Correction 2026-12-26, the quote is kept as given: "his L1 to L5" are points of a model's read for Eldon's side; Eldon has not read #1024 line by line himself. The same holds for its points N1 to N5 in this change. #950 comment 8101961713.)
- Points: M1, keep the document's `creation` in `engine_json` and compare it at each use, for customers, accounts, items, suppliers and warehouses; refuse with list, row, field and a plain sentence; a record stored without it is refused the same way or brought forward safely (say which and why). Item 10, the smallest safe step from layout 1 to layout 2, once, behind the lock row, tested for an empty old store, a filled one, a second run and a failure half-way. L5, one list in "Still open" of the README with his 11 points. Texts in Arabic and English, with his Arabic word for the balance sheet.
- Never: change `LIVE_POSTING_ALLOWED` or the test that pins it, build an entry point, post outside the one transaction, loosen a refusal, answer an open founder question (stock with the value 0.00, look-alike names, keeping customer data, mid-year income and expense), name the engine in a text a person sees.
- Limits: only the PR's files and the importer and its tests; about 400 lines without test data; offline tests only, no bench run; no git writes.

## The brief of this slice (coordinator 266)
- Goal: every point closed in code or text, and the README list says truthfully what is still missing before the switch-on.
- Points: #1024 Eldon N1 to N5 and our fix-check's three Lows; #967 Eldon M1 to M5, Lows 1 to 6 and items 15 and 2, each checked at this head before touching it.
- Not in this slice: stock with the value 0.00, income and expense lines in mid-year, how long customer data is kept, the operator's step for very large openings (ERP-041), the switch itself.
- Never: switch the import on, write ledger rows any other way, round or change an amount, fill in or guess a creation time, remove a refusal, name the engine in a text a customer sees.
- Limits: the importer, its ERP-013 tests and this log; about 400 lines; offline tests only, no bench run; no git writes.

## Files touched
Paths are under apps/engine/change_engine/change_engine/.
- importer/live.py: N1, the creation read also reads the name and needs it exactly equal to ours; N3, no failure row after IMP-BUSY (one operator-log line instead).
- importer/errors.py: IMP-RECORD-CHANGED names the way out for a deleted record and is true for a row kept without `creation` (N2, fix-check Low 2), English and Arabic.
- importer/live_schema.py: rollback when there is nothing to do (fix-check Low 1); `ADD COLUMN IF NOT EXISTS` with the table's own column text (fix-check Low 3).
- importer/validation.py: preview notes from the rows as sent, before an account is filled in (#967 Eldon Low 3).
- #967 Eldon Low 1, last test gap: an open amount no approved line names (`live_check.py`, the branch that names no row; tests only).
- importer/README.md: the above, the customer picker (#967 item 15), the waits left after N3, the "Still open" list.
- tests/test_erp_013_live_eldon_1024.py (14 new tests, one old test moved to another first code), tests/test_erp_013_live_adapter.py (the stand-in's creation read).

## Every point and its test
Tests are in tests/test_erp_013_live_eldon_1024.py unless named; "red" means the fix was taken out once in a scratch copy (deleted) and the test failed.
- #1024 N1: fixed; `test_n1_a_rename_that_changes_only_capitals_...` (five kinds, update and opening line), `test_n1_in_an_opening_the_reason_is_...`; red.
- N2: fixed (text); `test_n2_...`; red. The new-code way out is by reading (a new code is a new key; an opening line must name the record by that code), not run on the engine.
- N3: fixed; `test_n3_...`; red. N4: test `test_n4_...`; red. N5: this log.
- Fix-check Lows 1 and 3: `test_fix_check_lows_...`; red. Low 2: `test_n2_...`. Its test gaps: `test_fix_check_gaps_...` (rows in another state table, stamp and column read again; 3 breakages red); the ALTER text is now the table's own (`ENGINE_JSON`).
- #967 M1 to M5: already closed in 8fb8295bb (test_erp_013_live_switch_on.py: `test_m1_draft_opening_...`, `test_a_value_set_by_hand_...`, `test_m3_stock_the_warehouse_held_...`, `test_a_file_that_renames_a_party_...`, `test_m5_...`).
- #967 Low 1: five gaps closed in 8fb8295bb (switch_on `test_low_1_*`, `test_low_9_nothing_of_a_refused_...`, which checks `_saved` and `_posts`); the sixth now, `test_967_low_1_an_open_amount_no_approved_line_names_...` (red) and `test_967_low_1_an_open_amount_on_a_party_...` (red).
- #967 Low 2: switch_on `test_a_trial_balance_account_missing_at_posting_...`, `test_low_2_...`. Low 3: fixed now, `test_967_low_3_...` (one file and parts; 2 breakages red). Low 4: the item 10 step of #1024, `test_item_10_*`. Low 5: switch_on `test_low_5_...`. Low 6: the 8fb8295bb log keeps its brief.
- #967 item 15: the card, switch_on `test_a_new_customer_carries_our_code_on_its_card` and bench test 14; the picker is left (site setup). Item 2: left (two connections, README point 5).

## Tests
- ERP-013 offline, four groups side by side: 339 + 328 (15 bench-only skipped) + 182 + 222 = 1071 passed.
- 13 breakages in all, each red. No bench run in this slice.

## Decisions
- N3: no failure row after IMP-BUSY rather than a shorter lock wait: no lock and no timeout changes, and it is shown offline.
- N1: the name is compared in Python after the read, not by a binary comparison in SQL, so capitals and accents are both caught exactly.
- #967 item 15: the code is on the customer card; showing it in the picker uses the engine's existing search-fields setting, which is site setup outside the importer: described, not done.

## Tokens or cost
Unknown.

## Next step
ERP-013: the README list "Before `LIVE_POSTING_ALLOWED` may change" (ADRs Accepted, the bench job, two connections with the wait measured, due dates and the UAE path, the accountant's answers, data keeping, ERP-041, the trusted entry point, the switch PR).

## Fix round 1 (#1045 round 1 read, five Lows; Claude Opus 5.5)
The brief of this round (coordinator 267), quoted for ADR-0031 condition 4:
- Goal: "the five Lows are closed." Done means: "each fixed with a test that is red without it (show it red once), or answered with the reason."
- Points: L1, tests for an accent case, a composed/decomposed case and an honest Arabic name that must pass; L2, the exact check if it stays small and no confirmed behaviour changes, else one README sentence; L3, the log line after IMP-BUSY names the user (the user id only) and a test that IMP-RECOVERY still gets its failure row; L4, L5, README wording.
- Never: turn the import on, change an amount, a rounding or a total, or name the engine in a text a customer sees.
- Limits: importer/live.py, importer/README.md, their tests and this log; about 80 changed lines; offline tests only; no git writes.

- L1: tests added (`test_1045_l1_...`: "Café" read back for "Cafe", composed and decomposed both ways, an honest Arabic name that passes); red against a compare blind to accents and letter form (3) and an over-strict one (Arabic, 1). No code change: the compare was already exact.
- L2: the exact check taken, not a README sentence: in the equal-names rule a holder with the `creation` of a record of ours and our name in other capitals gives `IMP-RECORD-CHANGED` (`_equal_names`). It only changes the code of a refusal that already happened; no existing test's expectation changed. A first, wider form (any other name with our `creation`) turned two confirmed tests red (`test_every_other_record_holding_the_name_is_refused`, whose fakes share one `creation`), so it was narrowed to capitals only (the case the review described). A rename in accents only on this path still gives `IMP-DUPLICATE` (README says so). `test_1045_l2_...`; red.
- L3: both operator lines after `IMP-BUSY` add the user id, nothing else of the user (in the books the session user, usually an email address; the README says so); `test_1045_l3_...` (the busy line; `IMP-RECOVERY` still writes its failure row) and `test_the_failure_row_that_waits_too_...` (the other line); red for each of the three.
- L4, L5: README wording (a new code clashes only for customers and suppliers; the web server not serving the operator log is UNVERIFIED and in point 4; stock worth 0.00 in "Also left").
- The switch stays off; no amount, rounding or total changed; no engine name in customer text.
- Tests: ERP-013 offline, four groups side by side: 209 + 238 (15 bench-only skipped) + 391 + 239 = 1077 passed. 7 breakages in this round, each red.
