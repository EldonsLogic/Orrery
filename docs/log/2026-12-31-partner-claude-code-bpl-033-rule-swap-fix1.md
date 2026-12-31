# Session log: bpl-033-rule-swap-fix1

Date: 2026-12-31
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-033

## Summary
Fix round 1 of the first full read of #1222 (Tier 3): the two Medium findings and the Lows that are ours. A workflow step
on a record type where the engine has a workflow on that the adapter's record does not hold live is now refused
(`protected_subject`) at plan and on the engine before any write, and read again in the transaction of the switch,
where one that appears only then holds the run for a person (M1, option a).
A report with filters is let through only when it equals the one the site holds except its labels (M2). The undo kinds
that give no access are now a list; every other kind, also an unknown one, counts (L2). A replacement that did not finish
names a definition it left stored and says the old one is still on only when a read shows it (L3). The
"never a moment without a workflow" sentence is scoped to plans applied through the adapter (L1); the README says the
write-back overwrites a hand change of the other workflow (L4).

## Files touched
- apps/engine/change_engine/change_engine/adapter/engine.py: `_unheld_flow_on` (plan), `_held_flow_ids` and
  `_flow_step_types`; `_exec` gives a workflow step the ids the record holds (`held_flows`); the report filter exemption
  compares the whole definition but its labels; `_may_give` counts every kind not in `_GIVES_NONE` and every
  `field.set_property` whose property is not in `_PROPERTIES_GIVE_NONE`.
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: `active_workflows` (a read that raises on failure),
  `FrappeRuntimeBackend.active_workflows` for the plan, `_refuse_unheld_flows` before any write of a workflow step, a
  locking read in `_FieldDeploymentAdapter.apply_workflow` just before the switch (and before a first workflow or an
  update in place), and the outcome of a replacement that did not finish (`_unswitched_outcome`).
- apps/engine/change_engine/change_engine/tests/test_bpl_033_rule_swap.py: a change on a type with a hand-made workflow
  is refused and the hand-made one stays on (with a control: with the checks taken out, the check notices); a refusal at
  plan, under the step's own id, for a rollback, for one made after the plan, for a disable, a failed read; one made just
  before the switch or before a first workflow holds the run for a person with the hand-made one on; the outcome of a
  replacement that did not finish (three cases). The read-back test now triggers on the read that shows the new
  workflow, not on a read count.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_rule_swap_real_bench.py: the engine's own lookup of the
  type's workflow (its cache read once before) after the swap and after the way back; through the adapter, a workflow
  made by hand is refused at plan and stays on; workflows on Customer from before the class are off for the class and put
  back after. Run on an own bench stack: all 7 tests of the module ok (the run's later CE-SEC-005 phase then hit its local
  time limit in another module, so the BPL-027 bench class was not reached there).
- apps/engine/change_engine/change_engine/tests/test_bpl_033_unenforced_settings.py: the same filters with more readers,
  other columns or another entity are refused; a change of the labels only still plans.
- apps/engine/change_engine/change_engine/tests/test_bpl_033_undo_says_so.py: the table of undo kinds (an invented kind,
  `component.disable`, `entity.add`, `entity.set_property`, `binding.add`, the `hidden`, `target` and `computed`
  properties count); end to end with no record: a workflow, an approval, a report and a field's `readOnly` in the undo
  are each refused with nothing written.
- apps/engine/change_engine/change_engine/tests/test_bpl_027_fixture_real_adapter.py, test_06d only (path given by the
  coordinator for this round): its plan part now runs on a fresh simulated engine. The engine of its first part holds the
  fixture's workflows outside any adapter record, which a plan now refuses; the role grant checks are unchanged.
- apps/engine/change_engine/change_engine/adapter/README.md, docs/decisions/ADR-0193 (still Proposed): the scope sentence,
  item 4, a new item 6, the consequences; the README notes that after a crash past the switch a later workflow step on
  that type is refused until a person has settled the site.

## Decisions
- None new. M1 option (a) as the brief and the read recommended. ADR-0193 item 5: the coordinator (Claude
  Opus 5.6) brought its text in line with the code (which kinds of undo step count); the rule itself still needs a founder.
- After the fix-check of 4359cfaf (review 6574113466, Claude Sonnet 5.5, RULES 42 PASS, two Lows N1 and N2): text only, by the
  coordinator (Claude Opus 5.6). ADR-0193 item 6, the README and one docstring say that the active workflows are read
  through the adapter's own session, not with the caller's rights (N1); the README names the engine's filling of empty
  states when a workflow is saved (N2). No code line changed.

## Tokens or cost
Unknown.

## Next step
The second read (fix-check) of #1222 on the same model as round 1. The bench module also runs in the CI bench job.
