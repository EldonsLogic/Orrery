# Session log: bpl-033-rule-swap

Date: 2026-12-31
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-033

## Summary
A workflow that replaces the one active on its type now goes on in the same commit in which the old one goes off, a stop
between the two steps puts the old one back in one commit, and a report filter that nothing applies is refused (Q-961
option 1). The rollback of an apply that kept no record of the site before it refuses every undo step that may give
access, before any write (ADR-0193 item 5). BPL-033 is set `done`. Card 52: the partner, 2026-12-31, "A as recommended for all" (PR #950, comment 8250066667); Eldon's side on
Eldon's general word of 2026-12-30 (comment 8235789904).

## Files touched
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: inside a workflow deployment, the deployment adapter notes the engine's switch-off
  of the old workflow and writes it in one transaction with the new one, read back as the one active workflow before the
  single commit; `workflow.disable` takes the other live workflow of the type and writes it back first when the disabled
  one is on.
- apps/engine/change_engine/change_engine/adapter/engine.py: `_flow_fallback` (the other live workflow of the type),
  used by the executor and by the plan check (`_sim`); `_refuse_flow_gaps` (a plan that leaves a type with none before it
  brings one on it is refused at plan); a report filter nothing applies is refused in `_refuse_unenforced`.
- apps/engine/change_engine/change_engine/adapter/README.md: the table rows and the paragraph on replacing a workflow; the
  report filter paragraph.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_rule_swap.py (new): apply, a fault at each step, three crash
  points with the replay after them, rollback, a fault in the rollback, a second apply; every commit observed.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_rule_swap_real_bench.py (new): on the pinned bench, read
  from a second connection after each commit: the backend's switch, a control with the one commit taken out, a switch that does not
  read back, and the whole adapter (apply, rollback, a second apply, a fault at the second step, a crash between the
  steps with the replay). Run green on an own bench stack, twice, with nothing left behind.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_held_points_fix1.py: the swap test now expects the swap to
  plan; the undo of a second workflow alone now writes the first one back; a restore of a workflow in one plan meets the
  gap check.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_unenforced_settings.py: three report filter tests.
- .github/workflows/tests.yml, infra/dev/docker/run_real_bench_ci.py: the two new test files wired.
- adapter/engine.py `_undo_leaves`, `_may_give`: with no record, an undo step that may give access counts as left.
- tests/test_bpl_033_undo_says_so.py: an old apply with a role in its undo is refused with nothing written; an old
  apply with no role step, and one that only switches a role off, still roll back.
- tests/test_bpl_033_compensation_reads.py: the tests of "no saved read" keep the record of the site before the change
  (they test the saved read, not the record); the tenant test sets the record check aside.
- docs/decisions/ADR-0193 (Proposed) and its INDEX row; docs/PLAN.md row BPL-033 `done`; docs/open-questions.md Q-961.

## Decisions
- ADR-0193 (Proposed, Tier 3): card 52, Q-961 option 1, and the fail-closed undo of an apply that kept no record.
  0192 is used by an open pull request, so this takes 0193.

## Tokens or cost
Unknown.

## Next step
Tier 3 reads (two models, RULES 42 security read) and the other side's approval of the head (ADR-0164); the bench
module runs in the CI bench job after merge. Eldon's side may narrow the contract note on 0.4.3 for old applies.
