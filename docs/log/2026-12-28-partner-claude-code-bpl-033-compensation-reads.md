# Session log: bpl-033-compensation-reads

Date: 2026-12-28
Author: partner
Tool and model: claude-code, author model Claude Opus 5.5 (high effort; committed by the coordinator)
Plan IDs: BPL-033

## Summary
Fix round 2 of the older-Mediums pull request (#1128): closes Medium 1 and Low 2 of the review of Eldon's side of 28 December (a failed plan that is undone gave a role its first read of a closed field), corrects the README sentence on a `widget_` grant (an older Low), and writes both founders' answer on reports set up directly into ADR-0161.

## Files touched
- `adapter/engine.py` (the compensation, and the read in the prepare stage it needs): before the first write, `_ruled_fields` and `_closed_reads` read on the engine which ruled fields outside its rule each role reads and on which types it holds rules; `_clamp_reads` holds every role write of a compensation (the undo of a role step and `_rehide_added`) to that read, per grant (a grant on a type where the role held no rule is left out; a closed field it did not read is hidden as well); when a step took effect, the read is taken again after the compensation and a new read ends it `recovery_required` (logged with the ids). A ruled field is judged on its own engine type (a child entity's own type included) and, for a child, through its holders.
- `adapter/README.md`: the rule, the reads a role can lose (named), and the `widget_` sentence (round 2 below adds the rollback).
- `docs/runbooks/adapter-recovery-required.md`: the case of a compensation stopped by the read after it (how to recognise it, what to do), and a pointer from case A.
- `docs/decisions/ADR-0161-who-may-change-a-report-directly.md`: both founders' verbatim answers with links; the sentence that let a later plan replace a direct report is gone.
- Tests: new `test_bpl_033_compensation_reads.py` (14 tests, 21 subtests), named in `tests.yml`.

## Decisions
- One rule for every step instead of a further list of cases: compare what each role reads before the run with what the compensation would leave, and narrow only the engine's copy of the role (the record keeps it as written, so the export hash still matches).
- A grant is left out (not given a hide) where the role held no rule before: that keeps a grant the engine withheld withheld, and covers a child entity's field, which a hide on the holder cannot close.
- Found in round 1, fixed in round 2 below: a rollback that finishes was not held to the reads before it; on the simulated engine the reviewer's plan, applied and rolled back, gave `mgr` the read of `secret`.

## Evidence
- Before the fix (start 76efa450): the reviewer's case red at step 3 and at step 5 (`mgr` reads `custom_secret`); 16 of the new tests red on the old engine file.
- After: new file 14 passed, 21 subtests (a fault at every step of three runs: the reviewer's plan, a plan with every kind, the rollback of the reviewer's plan); BPL-033, BPL-027 and CE-SEC-016 groups 747 passed, 33 skipped; the five engine groups after the last edit 568, 1617, 202, 942 and 693 passed, none failed.
- Breakages on copies, each red: the left-out grant, the added hide (Customer and a child entity's own type), the clamp in `_rehide_added`, the clamp on the undo, the read after, the "a step took effect" condition, the child type in the read and in the clamp, `entity.add` taken out of the added fields (Low 2).

## Round 2: a rollback that finishes
The rule, set by the coordinator: after a rollback a role reads a closed field only if it read it on the engine right before the rollback, or right before the plan the rollback undoes; a rollback gives back what was there, never more. A first try held a rollback to the read right before it alone; it turned a slice C test red (`clerk`, narrowed by a plan, must read `secret` again after the undo), so it was stopped and the rule widened to both moments. That test is unchanged and green.

Files touched in round 2:
- `adapter/engine.py`: the apply saves its read with its prepare intent (`closedReads`) and marks it `finalized` when it finishes; a rollback loads it (`_saved_reads`: this tenant's rows for the artifact it undoes, only a finished apply not yet undone, only what all of them found) and marks it `undone` when it finishes. Each role step of a rollback is held to both reads (`_rollback_role_step`, hides only: a grant the plan took away comes back), a grant on a type that holds a closed child field the role read at neither moment is left out (a hide there cannot close it), and a read before finalize ends the rollback `recovery_required`. No saved read, or one that does not read as written: only the read right before the rollback counts, the rollback finishes, and a warning names each (role, entity, field) kept hidden, never a value.
- `adapter/store_api.py`, `adapter/storage.py`: `prepare_intents(tenant, artifact)`, tenant-checked; the MariaDB store inherits it (no table change, the read rides in the JSON payload).
- `adapter/README.md`, `docs/runbooks/adapter-recovery-required.md`: the rule, the fail-closed warning, a rollback stopped before finalize (case C, never cleared as it stands), and the hand-made inverse bullet (closed on the engine; the record part stays for D2).
- Tests: `test_bpl_033_compensation_reads.py` grows to 38 tests (both moments, each alone; no saved read; six unreadable shapes; replay; another tenant's row; failed first then applied; a failed rollback then one that finishes; applied again after its rollback; two saved reads; no warning when a read was saved; a grant the engine withheld given on a rollback with its hide; a child field through its holder, both ways, and named when no read was saved; the read after a field an `entity.add` brought; each new write or read after the steps failing ends `recovery_required`); `test_erp_026_durable_adapter_state.py` gets one store test that every store runs.

Decisions in round 2:
- The saved read lives in the prepare intent, not in the site record: the engine's copy of the site refuses any key it does not know in the config or the applied record, and the backend file was out of bounds.
- Which run is undone: the intent table has no order, so "finished and not yet undone" is written into the payload instead of guessed from rows.
- The warning has no contract field to ride in (the apply and rollback outcomes carry none): it is a log line, and the README and runbook say so. Not changed: the contracts.
- The first try's tightening "a rule with every right off is no rule" is taken back: it was added so a breakage test of the first try would go red, it changes no closed-field outcome, and a rollback no longer leaves grants out; the round-1 form is back. That a rollback leaves no grant out (other than on a holder) has its own test now.
- Named, not changed: a ruled field the plan put aside and its rollback brings back stays hidden from a role written by the rollback even if it read it before the plan (the N4 hides are taken before the rollback's first step); narrower, never wider.

Evidence of round 2:
- New and changed files: 38 passed, 29 subtests; the slice C file 38 passed, unchanged. Store test on SQLite and on a MariaDB 10.6 container: passed (the dump and restore test skipped, no container name set).
- Engine groups after the last edit (3 workers each): 568, 1617, 202, 943 and 717 passed, none failed.
- Breakages on copies, each red in a named test: the saved read not added (also the slice C test), the read before the rollback not added, `closedReads` not saved, `finalized` not saved or not required, `undone` not marked or not skipped, each unreadable shape let through, union in place of intersection, the warning and its notes (an added hide, a holder grant left out), the warning when a read was saved, the rollback clamp, a grant left out on a rollback, the holder grant, the holder read, the read before finalize, the tenant filter and the tenant check of the store. The round-1 breakages, again on the final code, each red.
- Docs check 0 errors (1 old warning); hygiene OK.

## Tokens or cost
Unknown. Advisor calls: 2 in round 1, 2 in round 2.

## Next step
BPL-033: the coordinator reviews, commits and asks Eldon's side to read the new head (#1128).
