# Session log: bpl-033-held-points-fix2

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (builder; advisor consulted four times)
Plan IDs: BPL-033

## Summary
Fix round 2, the last, of #1171 (held point 2 of BPL-033), for the fix-check of round 1: the open Medium M2 (cost of
many steps on one element) and the stale texts. The inverse check keeps each state of one element once by its content,
runs each undo of a kept state once and judges each state once, so the walks back from every step share their states.
An entity's own property step and a field reorder that names every key its list may hold no longer make the entity one
part. On the simulated engine, 500 forward and 500 inverse steps on one element now take 2 to 3 s through a whole plan
(the reviewer's runs before: 155 s for 499 steps on one entity, 22.5 s on one workflow, 15.7 s on one role). The new
seeded comparison found plans where the split by element gave another index than the full walk: a step or put-aside
entry that places an element under another id than its pointer's (a definition of another id, a set of `id`); the
whole record is now one part for such a plan, and 4,800 seeded plans give the full walk's index. Simulated engine only.

## Files touched
- apps/engine/change_engine/change_engine/adapter/engine.py: `_inverse_widens` compensation walks over kept states
  (`_content_key`, `_copy_part`, per-element undo queues, put-aside entries counted only where an undo reads them, a
  cheap test for a state that adds nothing wider than its stop); `_split`: `_own_property`, a reorder that names every
  key, `_moves` (the whole record one part), the put-aside entity line removed; `_pointer_part`, `_judged_part`,
  `_part`, `_part_key` for the whole record.
- apps/engine/change_engine/change_engine/adapter/README.md: held point 2 cost text (both numbers, the known gap), the
  bench fact on the hidden mark, a paragraph on replacing a workflow in two plans, H1 wording.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_held_points_fix2.py: new; the seeded comparison with the
  full walk (2,400 plans) and two fixed plans where a field differs from its stop only in
  who sees it, the counts of runs and judgements for seven one-element shapes, the split of the two entity
  shapes, the state key and copy.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_held_points_fix1.py and
  apps/engine/change_engine/change_engine/tests/test_bpl_033_held_points.py: wording only (see below).
- docs/log/2026-12-30-partner-claude-code-bpl-033-held-points-fix1.md: wording only; that log is part of this unmerged
  pull request.
- apps/engine/change_engine/change_engine/tests/test_bpl_050_value_keys.py: the option restore now gives the definition
  held, as the compiler sends it (the Blueprint node copied verbatim, contract 5.6 restore rule, ADR-0072 item 5), and
  the value-only form is asserted refused before any write with the option still aside. It was red at the round 1 head
  (the required python-tests check, deploy-path durability step); the plan refused that form at plan before round 1 too.
- .github/workflows/tests.yml: the new test file in the BPL-033 step.

## Decisions
- Test names and comments about a retained element were reworded; every case and assertion is kept (3 tests and 13
  assertions before and after).
- The put-aside entity line of `_split` was redundant: `_wider` never reads a put-aside entry and `_exec` reads one only
  for an add, upsert or enable on its own pointer, a step that makes the entity one part itself. Removed; seeded sites
  with an entity, field, relation, option, role and workflow put aside are in the comparison.
- Known gap, for the founders: an entity kept whole (a step that changes it as a whole) with many field steps whose
  walks share no state still costs about the cube of its steps (200 steps: about 33 s of checking, 17 s before this
  round); so does a plan checked with the whole record as one part (`_moves`; 200 steps about 7 s, which before this
  round was checked fast but not as the full walk). 500 steps on an entity kept whole that share states: about 4 s of
  checking, about 6 s through a plan. Closing it needs a part model below the entity, or a new refusal at plan; neither is
  built here.

## Tokens or cost
Unknown.

## Next step
BPL-033: the founders' answer on the known gap above; Eldon's re-review of #1171.
