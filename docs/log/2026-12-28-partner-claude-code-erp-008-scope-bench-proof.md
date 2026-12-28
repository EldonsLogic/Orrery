# Session log: erp-008-scope-bench-proof

Date: 2026-12-28
Author: partner
Tool and model: claude-code / opus-5.5 (effort high as configured)
Plan IDs: ERP-008

## Summary
ERP-008 slice S1b: a real-bench test that measures what the pinned engine (frappe 15.131.0) does with record-level user permissions, written by hand on the site with no adapter code. It was run on a throwaway local bench (12 tests, OK, about 16 seconds; 30 OK in CI order with the BPL-068 and ERP-037 modules) and wired into the real-bench job.

## Files touched
- `apps/engine/change_engine/change_engine/tests/test_erp_008_scope_real_bench.py`: new. Covers DENY-16 (branch, single read and list), DENY-17 (owner only), DENY-39 (link search, `validate_link`), strict user permissions off and on, an empty link field, a link held only on a line, a warehouse tree with and without `hide_descendants`, a branch against a warehouse, a holder with no row or a row for another type, a strict-on matrix for rows for every type and rows limited to Sales Order, and a place search with and without a reference type. Every deny has an allowed control, except the `hide_descendants` one in test_04.
- `infra/dev/docker/run_real_bench_ci.py`: the new module runs in the CE-SEC-005 phase, right after `test_bpl_068_real_bench`.

- `.github/workflows/tests.yml`: the new file is named in the list of tests that only the real-bench job runs.

## Review
Round 1 with RULES 42 by Claude Sonnet 5.5, effort high, at `5efc8668`: RULES 42 PASS; one High (the missing name in `tests.yml`), two Mediums and the texts of Lows 1 to 3 closed in the next commit. Lows 4 (no minimum count for the phase), 5 and 7 (what a crash or a failing clean-up step leaves behind) stay open as limits; both turn the run red.

## Decisions
- None. Engine facts that differ from the design, asserted as the engine behaves:
  - A link held only on a line denies the single read, but the list still shows the record. This breaks DENY-16 "reads, lists".
  - `validate_link` returns the name of a record outside the user's scope. This breaks DENY-39 "existence not leaked".
  - Rows limited to Sales Order scope a warehouse search only when the caller names Sales Order as the reference type. This breaks DENY-39 for the row shape ADR-0039 item 4 names.
  - A user permission on a branch does not reach warehouses. The place rule of ADR-0153 (on PR #1011) item 5 must therefore be written as warehouse rows.
  - With strict off, an empty link is open.
  - With no row, nothing is restricted.
- This alone does not meet ADR-0039 item 14. Not measured: DENY-16 links on save, DENY-39 on Customer and Employee and through `search_link`, any search with strict on, an empty warehouse on a line, Department, ignore flags, DENY-34, DENY-35 and empty values. DENY-16 (a line link in the list) and DENY-39 (`validate_link`, the reference type of a search) fail on the raw engine and need our own code around it.
- What stays on the throwaway site after the run: audit rows (Deleted Document), event outbox rows of the warehouses, possibly Contacts, and an empty `custom_erp008_branch` column. The review found no later module that reads them.

## Tokens or cost
Unknown.

## Next step
ERP-008: ADR-0039 acceptance (D-1, D-3 and D-5 answered), then S1 (`role_scopes.py`), which must handle the list gap, the `validate_link` leak and the search reference type named above.
