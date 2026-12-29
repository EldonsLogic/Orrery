# Session log: bpl-033-doors-say-who

Date: 2026-12-28
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: BPL-033

## Summary
BPL-033 slice E: the direct report doors refuse a call with no reader role and keep the signed-in user in what they
store, from the intent row on; the undo's hold names who started it; a plan sees a held record type for a report step,
the legacy fix in place too. Two items of the brief (the Lows of the failed undo and the older site's write or export on
a closed field) were left out for size and kept as a separate patch for a later slice.

## Files touched
- `apps/engine/change_engine/change_engine/guarded_apply/report_engine.py`: no-reader refusal (door only),
  `requested_by` in the intent and in every stored outcome after it, never in an answer; a replay drops every user key.
- `apps/engine/change_engine/change_engine/api/endpoints.py` (`_insert_audit_row` only): while the door names its
  user, the main intent row gets the held answer with that user as its outcome.
- `apps/engine/change_engine/change_engine/adapter/simulated_frappe.py`: the offline engine keeps that outcome.
- `apps/engine/change_engine/change_engine/guarded_apply/rollback_engine.py`: `revert_started_by` in the report undo's
  hold; the maker kept in the hold and through a finished undo.
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`: the report step's held type at plan (the legacy
  fix in place too) and at readiness (`recovery_required`).
- `apps/engine/change_engine/change_engine/tests/test_bpl_033_doors_say_who.py`: new, 18 tests; named in CI.
- `apps/engine/change_engine/change_engine/adapter/README.md` and ADR-0161 (Proposed): the same rules in words.

## Decisions
- An explicit "All" reader is still taken by the door; only a call with no reader is refused (open for the founders).
- The intent row's user is carried in its outcome column (the held answer plus the user), not a new column, and only
  for the door; other kinds of change keep an intent with no outcome.
- Past the brief's size limit: items 6 (#1127 Lows 3 to 5) and 7 (#1118 Low 1) are left out, as the brief says.

## Tokens or cost
Unknown.

## Next step
BPL-033: items 6 and 7 as their own slice; the founders' answer on a plan replacing a direct change (#1120 point 3);
L-b of the #1128 fix-check (the compensation's extra role writes in the journal, `engine.py`).
