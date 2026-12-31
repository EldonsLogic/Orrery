# Session log: erp-025-statement-open

Date: 2026-12-31
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: ERP-025

## Summary
The engine's document method now prints a customer statement. Card 32 sets the two limits, and card 25 keeps the
second-account refusal. The partner answered both on 2026-12-31, "A as recommended for all" (comment 8250066667 on
PR #950). On card 32 Eldon answered A in person, as the card records. On card 25 Eldon's side answered A, on Eldon's
general word of 2026-12-30 (comment 8235789904).
The route stays off: no gateway handler exists (7e) and no site holds a key entry.

- **At most 250 entries per statement PDF.** The entries are counted as the user before the report runs. The row
  check before the PDF uses the same number.
- **Never more renders at once than processors.** The per-host slot count is the smallest of 4, the processors the
  engine may run on and its container's CPU quota. When the engine cannot tell, it takes one slot.
- **A render starts only while its slot lasts.** A slot frees itself after 40 s. If the read before the render left
  less than the render's 20 s and the kill, the method refuses with `document_render_limit` before the render.
- **A customer with entries on another account gets its own code.** That covers an advance account, a moved default
  account, a second receivable account, and an account in another currency not set on the customer. The code is
  `statement_entries_on_other_account`, and it comes before the report. It is never part of the ledger printed as the
  whole. The contract does not list the code yet: the exact text for Eldon's side follows in a comment on the PR.
- **The dates are checked before the record ids are looked up,** so a bad date answers the same for every id.
- **A finance-book entry refuses.** The report leaves out an entry of a finance book while the ledger sum keeps it,
  so a pair that nets to zero would print neither. The route refuses any such entry up to the end date, before the
  report, with the renderer's closing code.
- **The review Lows:**
  - #1195, Low 1: a customer with no group goes on to the company default.
  - #1195, Low 2: with a named company, an account of another company is the one 404.
  - #1213, Low: the worker test's group check counts an unreaped zombie as gone, and still fails on a living member.
- **A new test shows nothing outside the engine reaches the method yet.** No service or infrastructure file names the
  method, the route path or the key entry, and the method is the only caller of the route's statement.

## Files touched
- `apps/engine/change_engine/change_engine/api/act_as_hook.py`: the statement wired, the entry count in the header,
  the lease time check, the dates first, the new code passed on
- `apps/engine/change_engine/change_engine/api/render_leases.py`: `host_slots`
- `apps/engine/change_engine/change_engine/print_formats/document_reader.py`: the cap of 250, the new code, the
  finance-book refusal, the two #1195 Lows
- tests: `test_erp_025_act_as_document.py`, `test_erp_025_member_statement.py`, `test_erp_025_act_as_hook.py`,
  `test_erp_025_document_reader.py`, `test_erp_025_render_worker.py`, and the two real-engine files (test_05, test_08,
  test_17, new test_18 and test_19)
- `docs/decisions/ADR-0145-...md`: one addition to the switch-on list
- `docs/runbooks/customer-document-pdf-hosting.md`: CPU and hostname conditions

## Tests run
- Offline, every ERP-025 and ERP-016 file, the route guard and the sec_004 helpers: 688 passed, 44 skipped. One
  real-engine file cannot import the engine offline; that was there before and is not changed here.
- 19 changes to copies of the code, one per new check: each turned a test red.
- Real engine, fresh site, the whole CE-SEC-005 module list: 190 tests passed, 10 skipped, 1 failed (2 subtests) in
  536 s. The failure was the new statement-on-the-wire check. The PDF printed with `X-Document-Entries: 2` and no
  engine word, but the document number wraps in its column, so the text search missed it; the check was fixed.
- Real engine again, fresh site, after the fix and the finance-book refusal, the reader class and the act-as document
  class only: 30 tests OK in 166 s (test_05 statement on the wire, test_17, test_18 advance and foreign-currency
  accounts, test_19 finance-book pair).
- The contract's next version, applied on a scratch copy with the exact replacement text: the code-table test passes.

## Decisions
- None new. Cards 25 and 32 were answered before this session.

## Tokens or cost
Unknown.

## Next step
ERP-025: Eldon's side adds the new code to the contract (minor version). Then the gateway handler (7e), the reviewed
grant, PLT-030, SEC-024, the Arabic label review, the outside checks and a bound on the report's read of the history
before the period.

## Review round 1 fixes (#1221, first full read)
Model: claude-code / opus-5.5 (the author's model; the reviewer stays a different model).

- **Medium 1:** the ADR-0145 switch-on list now names a measured bound or a cheaper opening for the report's read of
  the history before the period, and a screen text for `document_render_limit` that promises nothing.
- **Medium 2:** the route's statement refuses a live entry marked as opening for the customer, account and company in
  the period, before the report, whatever the order of the dates: `statement_opening_entry_in_period`. One dated
  before the period still prints, and a cancelled one is left out as the report leaves it out. The page statement is
  unchanged: it prints or refuses by the sums, as before (its docstring now says so). The renderer's docstring no
  longer claims a refusal it cannot make. The switch-on list asks the accountant and a founder to decide the case of
  books opened inside the period.
- **Low 1:** card 25 cites Eldon's side's card answer (comment 8236878391 on PR #950) beside the general word
  (8235789904); card 32 cites Eldon's own answer (8235354739). The summary at the top of this log cited only the
  general word for card 25.
- **Low 2:** the finance-book refusal has its own code, `statement_finance_book_entry` (the partner's general word of
  2026-12-29, recommended option A). The contract text for Eldon's side is in the round's result, not in `contracts/`.
- **Low 3:** the comment on revaluation journals is corrected; the switch-on list names the refused customer and the
  rare pair the engine does not see.
- **Low 4:** below the root of its cgroup tree with no quota file, the engine counts one render slot.
- **Low 5:** runbook condition 5: no clock steps on the Redis host.
- **Low 6:** the route-closed test also reads `web/` and `connectors/`.
- **Low 7, Low 8:** the ADR sentence names the three codes, 250 entries, per-processor slots and the statement's
  order; 3.1 and 3.3 carry a note that card 32 changes their numbers.
- **Low 9:** the code-table test fails while its awaiting set holds a code the contract lists.
- The runbook index has its row for the PDF hosting runbook.

### Tests run
- Offline, the six ERP-025 files this change touches or reads: 279 passed, 2 skipped, 8,249 subtests passed.
- Nine changes to copies of the code, one per new guard: each turned its test red. The contract's next version
  applied on a copy with the awaiting set emptied: the code-table test passes; with the set left full, it fails.
- Real engine: not run in this round. The new count is the same permission-aware list call with one more equality
  filter; test_19 now expects the new code and runs in CI.
