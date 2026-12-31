# Session log: erp-013-due-dates-session-entry

Date: 2026-12-31
Author: partner
Tool and model: claude-code; builder Claude Opus 5.5, reviewer to be Claude Sonnet 5.5 (same family, a different model)
Plan IDs: ERP-013

## Summary
ERP-013 PR 3, which stands on PR #1226. It covers the two code points left on the switch-on list: a due date per
opening invoice (point 6) and an entry point that takes tenant, company and person from the trusted session only
(point 10). It also fixes the Lows of the reads of #1226 and Low 1 of the read of #1223 for Eldon. Low 2 of those reads (the
caller's rights) goes on the switch-on list. The live switch stays off.

## Files touched
- `importer/validation.py`: AR and AP lines need `due_date`, written year-month-day exactly, on or after the
  opening date (`IMP-DUE-DATE`, `IMP-DUE-DATE-EARLY`, with list, row and field). No date is filled in.
- `importer/live_post.py`: each opening invoice gets its line's due date, then the dates are read back.
- `importer/live_check.py`: `check_due_dates` reads the invoice and its live payment ledger rows back before the
  commit (`IMP-RECONCILE`, field `due_date`). The `stock_held_before` docstring now gives the full "before" case
  (#1226 read L-C).
- `importer/entry.py`: point 10. A body that names `tenant_id`, `company`, `confirmed_by` or `user_id` is refused,
  and so is a `confirmed_by` argument (`IMP-SESSION`). Each stage takes only its own arguments. Tenant, company and
  the person who confirms come from the session, which must hold exactly one company.
- `importer/errors.py`: three new texts in English and Arabic (`IMP-DUE-DATE`, `IMP-DUE-DATE-EARLY`,
  `IMP-SESSION`). None names the engine. The Arabic still needs a native reader.
- `importer/README.md`:
  - the entity table, Due dates and Engine entry point;
  - the operator log paragraph, narrowed to what test 06c shows (#1226 read L-A);
  - the full "before" case (L-C) and the customer-provided item (L-B);
  - retention recorded as decided, code owed in ERP-052;
  - the closing sentence matches the plan row (#1226 read Low 4), and point 4 says the job is green;
  - switch-on points 6, 8, 9 and 10 updated, with the caller's rights added under point 10.
- Tests:
  - fixtures carry explicit due dates, and the stand-in engine keeps them and refuses an early one;
  - new offline tests for points 6 and 10 and for #1223 Low 1, in `test_erp_013_live_switch_on.py`;
  - bench tests 06d and 06e;
  - Lows L-D, L-E, L-F and N1 of the #1226 read, in `test_erp_013_live_bench_switch_on.py`;
  - one pinned fingerprint renewed because its source now has due dates (the stock-only one is unchanged).
- `infra/dev/docker/run_erp_013_bench.py`: the minimum count is 30.

## Checks
- Offline: the ERP-013 test files, 1145 passed and 30 skipped (the bench classes skip offline). Bench runner test:
  14 passed.
- Each guard switched off once, offline. Each one turns a named test red:
  - missing date, early date, exact spelling, calendar check, both halves of the read-back, invoice date taken
    from the opening date;
  - body field, person argument, argument allowlist, one company, session tenant, person filled in, session
    filling tenant and company;
  - the three faults of #1223 Low 1 (held read keeping one warehouse per item, unit check keeping one line per
    item, filter by item only).
- Local bench, own project, removed afterwards: 30 tests passed.
  - 06d: a missing date gave `IMP-DUE-DATE` and an early one gave `IMP-DUE-DATE-EARLY`, both with row 1 and field
    `due_date`. The engine refused an opening invoice due the day before. The invoice and its payment ledger kept
    2026-04-15 (sales) and 2026-02-28 (purchase), although the customer had 10-day terms.
  - 06e: a body naming the tenant or the company was refused, and so was a `confirmed_by` argument, with nothing
    booked. The raw body was applied and booked for the session's tenant, company and user.
- Second local bench run, at the final state: 30 tests passed. 06d's control now shows the engine refusing the
  importer's own invoice due the day before, for that reason, while the same invoice due on the opening date goes
  in.
- A bench run in a scratch copy with two guards switched off (body fields not refused; the invoice taking the
  opening date as its due date): 06e and 06d went red. The read-back refused the second fault on the real engine
  with `IMP-RECONCILE`, field `due_date`.
- `check_repo_hygiene.py` OK, `scan_secrets.py` 0 hits, `check_docs.py` 0 errors (1 older warning),
  `check_off_until_checked.py` OK.

## Decisions
- None in the repo. Two decisions are used:
  - due dates: the partner's "A as recommended for all opened cards" (#950 comment 8253059538, 2026-12-31);
  - retention: "II: A" (2026-12-24, sprint log of 2026-11-26).
- An overdue opening balance cannot keep its true due date on the engine. Whether to book it another way is a
  question for the accountant (ERP-052).

## Tokens or cost
Unknown.

## Next step
ERP-013: all work on our side is built. What is left is Eldon's own line-by-line review (Q-303). Everything else on
the switch-on list is ERP-052's.
