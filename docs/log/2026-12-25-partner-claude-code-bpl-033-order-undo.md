# Session log: bpl-033-order-undo

Date: 2026-12-25
Author: partner
Tool and model: claude-code, author model Claude Opus 5.5 (committed by the coordinator, Claude Opus 5.6)
Plan IDs: BPL-033

## Summary
Goal (from the brief): "a change of the field order that was applied can always be taken back, also when a person put an
own field beside ours; when it could not be, it is refused at plan, before any write." Done for the cases a plan can see
(Eldon's items 28, 6 and 27 on #985, his reported chain-1 case included), with the texts of items 18 and 29, item 15 in
part, the tests of items 10, 11 and 13, and two Lows of the #1042 fix-check (point G). Stacked on #1042 (base 27a1228ad). Not covered, and not claimed: a person who adds a field
after the apply, after a second field of ours, can still make the undo impossible; it is then refused, nothing written.

## Files touched
- `adapter/frappe_backend.py` (field order code only): `placed_field_order` gives a field of ours that carries a
  person's field more weight than all our other fields (item 28, closes 6); `_field_order_plan` can judge a projected
  order; `field_order_refusals` places each stored inverse reorder on the order the forward would leave (item 27) and
  returns each refusal's own plan reason (item 15).
- `adapter/engine.py` (items 15 and 27 lines only): the plan passes the stored inverse and keeps `subject_missing` and
  `protected_subject`.
- `adapter/README.md`, `docs/runbooks/adapter-recovery-required.md`: items 27, 28 and both texts of 18 (read in the pinned
  engine source, frappe 60bcacf2 = v15.131.0: `customize_form.py:512-517`, `:633-649`, `:683-703`, `model/meta.py:487-522`);
  #1042 Low B (the mixed report case, the adapter's rollback traced: an update writes a new applied `dep_rep_` row, a
  report it made new is only disabled by a raw write and its row stays applied).
- Tests: new `test_bpl_033_order_undo.py` (23), one case changed and one added in the slice 5b file, one test in the n1
  file (#1042 Low A); `tests.yml` names the new file.

## Decisions
- The red slice 5b case `never_tears_a_hand_field_off` pinned the old choice, not the promise: `["c","h","a"]` now places
  `["a","c","h"]` (the person's field stays right after its field). A case that must still refuse (two carriers that
  would have to swap) took its name.
- Item 29: an owner-text bullet in the README's "way on for the owner" (the source of S4b's sentences).
- Item 15: the plan step now carries the refusal's own reason code. Telling a person's layout from a person's own field,
  and naming field ids, does not fit the plan's step entry (only the enum reason): a contract change, Eldon's lane; open.
- Evidence: 200 random simulated cases (scratch): every accepted plan applied and went back; each refusal caused only by
  the inverse really fails to go back without the check; none refused wrongly.

## Tokens or cost
Unknown. Advisor calls: 2.

## Next step
BPL-033: contract change for the rest of item 15 (Eldon); the owner text of S4b; the "accept this layout" step; Eldon's
ADR-0031 line-by-line read of #985 and of this PR.

## Fix round 1 of #1055 (Claude Opus 5.5; committed by the coordinator, Claude Opus 5.6)
Goal: "the plan names the step that is really wrong, and every step that can be undone is forecast." Answers the
fix-check (Claude Sonnet 5.5: M1, L1 to L4) and Eldon's side's model reads (five Lows).
- M1 and Eldon's first Low: a refused forward reorder is now the step its undo marks (`where` set before the read), and
  the undo of a refused forward reorder is not judged, so no step gets a second reason and a refused forward never hides
  an undo refused on another type. Tests: add then a missing field (`[ok, subject_missing]`), a person's layout save
  (apply answers step 2), two types; red on the old code, and the third red on the reviewer's one-line fix.
- L2 and Eldon's third Low: one engine-level test for a change whose only reorder is in its inverse (red without
  `*inv_list`). `if saved: pass` is equal today: the forward reorder must list every active key (`_order_is_active`), and
  a compiled inverse names the same set (the active keys plus the fields the forward adds), so the inverse names no
  engine field the forward's `insert_after` read did not already cover.
- L1: the README says the forecast is read before the writer's locks; a field a person adds during the run can still end
  a compensation `recovery_required`. Runbook :34 promises no more than "refused at plan".
- L4: not built (a README sentence). Probe (scratch, simulator, after the apply): a plain add, an add with a person's
  field after it, the item 28 swap and remove-two-add-one answer the same with or without the forward's steps; a
  hand-made change whose forward reorders and whose inverse does not, after a person's layout save, rolls back today and
  would be refused. So it could refuse a rollback a person needs.
- L3 and Eldon's fourth Low: stay on the BPL-033 list; one README bullet (an undo refusal reads like any conflict).
- Eldon's second Low: runbook :31 and :32, the two false sentences only (`report_changed`; `report_unverifiable` needs
  the adapter or a new report name). The PR for the direct report endpoints edits the same lines.
- Eldon's fifth Low: bench test_18e (swap with a person's field behind phone: apply, undo, both clean), minimum 29. Not run
  here; CI's bench job runs it.
Tests: slice5b + order_undo + n1 179 passed; the other BPL-033 files 292; BPL-027 offline 9 (29 bench skipped); ERP-031
bench-runner 31. Checks: docs 0 errors, secrets 0, hygiene OK, imports OK. Advisor calls: 2.
