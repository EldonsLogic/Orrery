# Session log: bpl-033-undo-holds

Date: 2026-12-28
Author: partner
Tool and model: claude-code / claude-opus-5-5
Plan IDs: BPL-033

## Summary
BPL-033 slice F: an undo of a workflow, property setter or form field whose first write failed with nothing written
gives its record type back, as the report undo does since slice D2 (#979 M1), also when its hold landed and its write
then raised; the report undo's answer says "held" only when a hold is or may be there, and the lines of its failed
tries last (bounded); the report door refuses "All", "Guest", blanks around a name and doubled names, and an undo that
puts back such readers says so (the partner's answers to M1 and M2 of the slice E read; Eldon's open); an older site's
role that reads a closed field gets no write or export of it from a plan (#1118 Low 1); the undo sets its own lock-wait
time. Left out: an unknown role name on the report door (needs the engine's role list and older test engines with
roles) and L-b of the #1128 fix-check (the contract's journal lists one entry per step).

## Files touched
- `apps/engine/change_engine/change_engine/guarded_apply/rollback_engine.py`: one give-back helper for every kind
  (`_clear_hold`, `_undo_target`), a write state for every kind, the given-back outcome put back exactly for the other
  kinds (their apply replays it), the landed hold read again for every kind, the failed-try lines (bounded), the
  lock-wait time before the hold, the answers when the hold's write raised, `open_to_everyone` on a report undo.
- `apps/engine/change_engine/change_engine/guarded_apply/report_engine.py`: the door's reader-name rules; a replay
  drops the earlier lines too.
- `apps/engine/change_engine/change_engine/adapter/frappe_backend.py`: `read_widens` also counts create, update,
  delete and export, by the engine's type name.
- `apps/engine/change_engine/change_engine/tests/test_bpl_033_undo_holds.py`: new, 25 tests; named in CI.
- `apps/engine/change_engine/change_engine/tests/test_ce_sec_016_revert_hardening.py` (2 tests) and
  `test_bpl_033_failed_undo.py` (1 test): they pinned the old rule (only a report undo gave its hold back) and now
  follow the new one; the error text still never reaches an answer, and an unreadable target still holds.
- `apps/engine/change_engine/change_engine/adapter/README.md`, ADR-0161 (Proposed) and the recovery runbook: the same
  rules in words, and every case that stays held.

## Decisions
- The other kinds give back only when their first write raised (a later write means an earlier one was committed),
  and only with the read-back of that write's target as proof; the refusal of `options` on a field that turned
  virtual stays held, as its earlier rule asks.
- Their given-back outcome carries no line naming who tried: their apply engines replay the stored outcome as it is.
- The undo's lock-wait time bounds metadata locks only; a row lock waits for the server's own setting, then the hold
  is given back. Bounding that wait needs the adapter's locking read (another file).
- The door's unknown-role check is left out rather than built half: a fail-closed read of the engine's roles would
  refuse every door call on the older offline test engines, which hold no roles.
- Three older tests pinned the old rule (the other kinds stayed held); they are changed to the new rule.

## Tokens or cost
Unknown.

## Next step
BPL-033: the unknown-role check on the report door (an adapter method and roles on the older test engines); L-b of
the #1128 fix-check once the journal question is settled; the row-lock wait bound in the adapter's locking read.

## Fix round 1 (read of #1135, and L3 and L4 of the read of #1128)
- M1: a report undo whose restore write returned and whose later step failed (cache clear, final record, lost
  session) now answers `open_to_everyone`; the hold row keeps it and a repeat (`DEPLOYMENT_ON_HOLD`) says it again.
  Before the restore call returned nothing is said; the runbook asks to read the report's readers then.
- M2: both founders answered "a direct call names real roles, "All" and "Guest" are refused" (Eldon's point 2 of
  2026-12-28). The report door now reads each reader on the engine under the locks before any intent
  (`missing_roles`, exact compare of the stored name; a failed read refuses) and refuses, by name and in plain words,
  "Desk User", "Administrator", a hidden character or another width of a name. The older offline test engines got
  the roles they name (test files only).
- M3: ADR-0161 records both founders' answers with their links; the header still says the partner's answer on items 4
  and 5 is open, which matches the body (no answer on record).
- L3 of #1128: a compensation that loses a read logs a warning, ids only. L4: README sentences corrected; the silent
  case of `_closed_reads` is written down as a follow-up.
- New tests: `test_bpl_033_undo_holds_fix1.py` (17, one a real compensation loss), named in CI. 14 of 14 one-line
  breaks turn tests red.
- ADR-0161 items 4 and 5: Eldon's "Yes to all 7" (8105769697) recorded for his side; the partner's answer stays open.
- Done now, so no longer a next step: the unknown-role check on the report door (decision and next step above).
- Lows of the #1135 read: L1 written in the ADR; L2, L3, L4 answered, not changed.
