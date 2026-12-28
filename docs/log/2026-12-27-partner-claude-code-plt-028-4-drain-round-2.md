# Session log: plt-028-4-drain-round-2

Date: 2026-12-27
Author: partner
Tool and model: claude-code / Claude Opus 5.5, high effort (author); committed by the coordinator
Plan IDs: PLT-028

## Summary
Fix round 2 of #1119 (slice 4, the drain of a late audit file), after the join of main with #1116 merged: closes Low 1, 2 and 3 and notes N1, N2 and N4 of the fix-check of round 1, and writes the partner's answer to four rules into the text. No logic change: drain.py changes in comments and docstrings only.

## Files touched
- Runbook "Leaving `failed_closed`":
  - step 6, rule (c) (L1): an exception. A row judged under a 4.7 mismatch stays evidence, and no later run lifts it. The store knows such a row by its flag (`above_watermark`, `late_after_store_mismatch`, `open_row:intent_not_verified`). It also knows by its own checkpoint: if that checkpoint was lost, or changed other than by the drain's records, at any time since the row's first item, nothing is lifted. The step says what the operator does then, and how this fits the fourth rule (keep both, linked, show the better one).
  - closing paragraph: the four rules, marked "partner: yes, Eldon: open"; the exception came after that answer and neither founder has answered it. The `.corrupt` file stays asked. It also lists the questions still open for the store (N2, N4, the reverse order, and the rows of a mismatch run that carry no mismatch flag), and adds one sentence for no checkpoint row and no marker (N1).
- Runbook table, late reasons (Low 3 of the read of #1116): the lock is checked only for being a plain file, not for its owner, rights or names.
- `drain.py`, comments only: the three stricter readings the partner agreed (late rows after a mismatch, a chain that differs at the watermark, who runs it) are marked "partner yes, Eldon open" in the docstring, two of them at their lines too. The comment on `DrainItem.key` now says the key carries the verdict.
- Tests:
  - New `test_plt_028_audit_spool_slice4_fix2.py` with 6 tests: the key holds the flags (L2); the `row` digest covers every column read, checked against each table's column count; the missing ids in the finish event are bounded to 16 ids of 64 characters (L3); and three tests of the L1 exception against the small rule store.
  - The rule store in `test_plt_028_audit_spool_slice4.py` now carries the exception, and keeps both sets of flags for the same kind, as rule (c) says.

## Checks
- All `test_plt_028_audit_spool*.py` files: 770 passed, 3576 subtests passed (`-n 24 --dist loadfile`).
- In a scratch copy, each guard was taken out. Red by a named test: the key without its flags; the digest over the first column only; the digest over all columns but the last; the missing ids with no count bound; the missing ids with no length bound; the rule store without its flag clause, without its checkpoint clause, or with the checkpoint compared at two moments only. Survived: the rule store keeping only the first flags for the same kind (no sequence of these files reaches it past the checkpoint clause; the merge follows the words of rule (c)).
- `check_docs`: 0 errors. `check_repo_hygiene`: OK. `scan_secrets`: 0 hits.

## Decisions
- The partner's answer, 2026-12-27, "11. A", agrees four rules: unproven evidence after a mismatch; nothing proven when the copy differs at the last confirmed point; who may run the drain, with each run written down first; and keep both, linked, show the better one. Partner: yes, Eldon: open.

## Next step
The fix-check of round 2 by the same reviewer model. Eldon's ADR-0031 line-by-line and the RULES 42 review are still needed (Tier 3).
