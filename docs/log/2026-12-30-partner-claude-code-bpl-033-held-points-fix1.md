# Session log: bpl-033-held-points-fix1

Date: 2026-12-30
Author: partner
Tool and model: claude-code / Claude Opus 5.5 (builder; advisor consulted four times)
Plan IDs: BPL-033

## Summary
Fix round 1 of #1171 (held point 2 of BPL-033), for both reviews of its head: the partner's read (review 6552261300:
M1, M2, L1, L2) and Eldon's review (H1, H2, M1, L1 to L5). The inverse check now judges a workflow on what the engine
writes of it and on the one workflow the engine keeps active per type; a plan or inverse that leaves a type with none,
another one or two live is refused at plan. The check runs element by element: 500 steps take about 0.4 s on the
simulated engine instead of about 111 s (the reviewer's run), proven equal to the full walk on 600 seeded random
plans. A retained element that is put back (GHSA-j384-g223-wfjp) is closed by the contract 5.6 restore rule, before
any write. An empty or missing inverse is judged. Each of the 52 guards listed in fix round 1 of the pull request turns
a test red when taken out alone. Simulated engine only; no real bench run here.

## Files touched
- apps/engine/change_engine/change_engine/adapter/engine.py: `_exec`: a retained element that is put back (H1,
  `_RestoreConflict`, contract 5.6 restore rule, before any write); `_refuse_loose_inverse` judges an empty or
  missing inverse and rejects an empty forward whose inverse widens; `_inverse_widens` split by element (`_split`,
  `_part`, `_sim`, per-element walks with counters); `_wider` reads a workflow through `_flow_view` and the active
  workflow per type (`_flow_slots`), and counts what it cannot read as wider by type checks; `_refuse_flow_pairs`.
- apps/engine/change_engine/change_engine/adapter/README.md: held point 2 text (workflows, settings and compliance,
  empty inverse, cost), H1 bullet, the field pair inside an entity put aside, admin role left after a rollback, orders
  table rows.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_held_points_fix1.py: new; one class per finding, the
  seeded comparison with the full walk, the counts, and one test per guard.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_held_points.py: the "not stuck" test now plans a step that
  names one of the held pair.
- docs/log/2026-12-29-partner-claude-code-bpl-033-held-points.md: one phrase that pointed to a file outside the repo
  now points to this log (Low 5 of Eldon's review); that log is part of this unmerged pull request.
- .github/workflows/tests.yml: the new test file in the BPL-033 step.

## Decisions
- H1 (GHSA-j384-g223-wfjp): closed by the contract 5.6 restore rule (`definition_conflict`), applied before any write
  wherever a step runs (`_exec`), so the record and the engine hold one definition; ADR-0180 has the adapter block what
  it cannot build in full.
  Existing tests that expect a compensation still pass unchanged.
- Old and new compared (the check at 13665aa3 against this round): on 1200 seeded plans, every one the old code refused
  is refused now, except 2 whose rollback is now refused at its own plan, before any write; the 45 newly refused are an
  empty inverse that leaves an existing element wider (27, H2) or a second workflow on one type (18, M1 (a)). On 55
  compiled one-change revisions of the trading fixture (28 more are refused by the compiler itself), all plan as before
  except a workflow replaced by one of another id on the same type in one revision (4 cases), now refused: the engine
  switches the old one off when the new one is written, and a compensation could not switch it back. Such a change is
  made in two plans (adapter README, orders table).
- Bench fact (run 52623270493, job 162842924287, real bench at head 13665aa3, job green): the case
  `TestBpl033HiddenMarkOnLevel0.test_the_hidden_mark_stops_no_read_on_level_0` passed, so the engine's hidden mark did
  not stop a record read on level 0 there. Points 7 (a) and 7 (b) of the read stay with the founders.
- Count of untested inner checks: none left among the 52 guards listed in fix round 1 of the pull request (the 14 of
  Eldon's review included); each was taken out alone and turned at least one test red.

## Tokens or cost
Unknown.

## Next step
BPL-033: the founders' answer on whether a rollback may answer `applied` while something the forward added stays, and
whether site settings (compliance included) are judged in an inverse; Eldon's re-review of #1171.
