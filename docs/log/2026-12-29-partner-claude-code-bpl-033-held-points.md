# Session log: bpl-033-held-points

Date: 2026-12-29
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (builder; advisor consulted twice)
Plan IDs: BPL-033

## Summary
The five held points of the engine adapter's field rules each have a verdict and a test that turns red when its guard
is turned round once. Fixed: two field ids on one engine field are refused at plan (point 1); a stored inverse that
would leave any access wider than before the forward stops the forward at plan (point 2); a child field with no column
is no longer counted as read through its holder (point 3, second Low of the read of #1128). Proven harmless: the saved
read is read for its own tenant only (point 3); an older site gets no write on a closed field from a plan (point 4).
Point 5: harmless for a ruled field restored while the added hides (N4) hold it; unknown for a restored field on level 0
(a field with no rule, or roles written before N4) until a new bench case shows whether the engine's hidden mark stops
a record read. Simulated engine only; the bench case is written and has not run.

## Files touched
- apps/engine/change_engine/change_engine/adapter/engine.py: `_refuse_column_aliases` (point 1); `_refuse_loose_inverse`,
  `_inverse_widens`, `_live`, `_wider` (point 2); `_closed_reads` reads a child field through a holder only when its
  column is there (point 3).
- apps/engine/change_engine/change_engine/adapter/README.md: the bullets these change (D2 record note, the field pair,
  the saved read, "Inside one apply", two rows of the orders table).
- apps/engine/change_engine/change_engine/tests/test_bpl_033_held_points.py: new, one class per point.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_nothing_ignored.py: one compensation test switches the new
  inverse check off, so it still proves the compensation follows the journal and not the stored inverse.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_older_mediums.py, test_bpl_033_undo_holds_fix1.py: one
  test each switches the new inverse check off around a set-up whose hand-made inverse it would refuse; no assertion
  changed. Same in a second test of test_bpl_033_nothing_ignored.py.
- apps/engine/change_engine/change_engine/tests/test_bpl_068_real_bench.py: a bench case for point 5 (hidden mark on
  level 0); it skips without a bench.
- .github/workflows/tests.yml: the new test file in the BPL-033 step.

## Decisions
- None new. Both refusals use the existing reason code `definition_conflict` and change no wire shape. The contract
  wording they would want (sections 5.4 and 5.7) is given to the coordinator for a founder, not written here.
- Where an undo ends, it may leave in place what the forward only added (a missing or wrong inverse step, contract 5.6)
  only if nothing is then wider than where the undo started. A first end check compared with the record before the
  forward alone and turned five existing tests red (two contract 5.6 conformance cases among them); a second, looser one
  let a role lose a hide on a field the forward added; the final rule sits between the two, and a compensation that
  stops early is held only to the forward's own state (a third form refused an ERP-046 case where the forward's own
  approval removal was simply left). No assertion changed. A
  rollback with such a leftover reports `applied` and leaves the added element live (as before; for the founders).
- Not built, named: a first-time `field.add` of a ruled field is readable (empty) between the add and the role step; a
  forward applied before point 2 rolls back held on the engine only; an inverse that narrows passes; site settings are not judged in the inverse check; four inner checks of the
  inverse walk have no test of their own (fix round 1 of #1171 pins each; see its log).

## Tokens or cost
Unknown.

## Next step
BPL-033: the founders' read of these verdicts; the bench test of whether the engine's hidden mark stops a record read.
