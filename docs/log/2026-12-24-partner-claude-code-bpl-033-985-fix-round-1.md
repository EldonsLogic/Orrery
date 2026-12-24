# Session log: bpl-033-985-fix-round-1

Date: 2026-12-24
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-033

## Summary
Fix round 1 of #985 (BPL-033 slice 5 B, the owner adds a field), on the merge of #979's new head. H1 and M1: an applied field add could be impossible to undo, because the compiler lists the fields a change adds, restores or removes at the end of the reorder's lists in two different orders; the adapter now leaves the running artifact's own `field.add` and `field.quarantine` fields out of the comparison with `previousOrder`, and the witness that no person moved them is the LAST field order we wrote (each `APPLIED` `dep_fo_` outcome stores its place). L1: two field order rows refuse as `definition_conflict`. L2: a person's layout save during the write held the type on the real engine; the write now stops before writing and ends clean (added beyond the review, which asked for text and proof). L3 tests added, L4 sentence in the README.

## Files touched
- apps/engine/change_engine/change_engine/adapter/frappe_backend.py: `reorder_own_fields`, `FIELD_ORDER_SEQ_KEY`, `FieldOrderRowConflict`, `_field_order_last`; `_field_order_plan`, `_write_field_order`, `field_order_refusals`, `check_ready` and `execute_step` take the run's own fields; the write raises `RefusedBeforeWrite`.
- apps/engine/change_engine/change_engine/adapter/engine.py: `_exec` and `_compensate` pass the running artifact's steps to a `field.reorder`.
- apps/engine/change_engine/change_engine/guarded_apply/property_setter_engine.py: `RefusedBeforeWrite`; a field order apply that raised it before writing is `FAILED_CLEAN`.
- tests: test_bpl_033_slice5b_field_order.py (17 new; six take their lists from the real compiler); test_bpl_027 class test_18c and test_18d.
- infra/dev/docker/run_real_bench_ci.py: `BPL027_MINIMUM_TESTS` 25 to 27.
- adapter README and docs/runbooks/adapter-recovery-required.md.

## Checks
- Offline: slice 5 B file 60 passed (17 new; 7 of them fail on the code before this round, the other 10 are guards). erp_046 271, bpl_050 + bpl_027 offline 89 (27 bench skipped), slice 5 A 41 (19 subtests), sec_022_review_followups_4 32 (622 subtests), phase2 property setter + erp_027 review + sec_021 32, infra test_erp_031 31: pass. test_ce_sec_005_live_http does not collect offline (needs the engine); not run.
- 25 one-line breakages of the changed lines in one scratch copy (one at a time): each caught by a named test, including the three L3 guards.
- Real bench: run 1 (tenant t_bpl033c255f) failed on a test error of mine (test_18c expected the quarantine steps `gated`; they plan `ok`), which left the site at v2 so test_18d and test_19 failed at plan; superseded. Run 2 (tenant t_bpl033c255f2, fresh site, REQUIRE_BPL027_LIVE=1): Ran 27 tests, OK, 0 skipped, judge exit 0; test_18c and test_18d ok; file hashes equal in the worktree, the export and the container. Both bodies were dry-run offline before run 2; no product code changed between the runs.
- check_docs, scan_secrets, check_repo_hygiene, check_plan_independence, check_engine_app_imports: pass.

## Decisions
- None new. The type-we-made branch keeps every field in its check (no stamp exists there to prove who moved one); the #985 review asked to leave the artifact's own fields out there too. Written in the README limits.

## Tokens or cost
Not measured.

## Next step
BPL-033 slice 5 C (child tables, relations, attachment, stock report) and slice 5 D (rest of the row); the owner text of S4b.

## Fix round 2 (#985 H2, and the runbook Low)
Same author and model (claude-code / opus-5.5), on 031e4d79.
- H2 (High): after a chain of our own changes and undos (remove a field, add one, undo, undo; or add, remove, re-add, undo, undo) a later field add or undo was refused `definition_conflict` with no person involved. The undo of a removal has no reorder, so our own setter and the compiler's `previousOrder` disagree. Fix: a setter equal to our last stamp is no longer compared with `previousOrder`. A person's move changes the setter and is still refused by the last-stamp check; a move and a move back, or a person saving our exact value, leaves the layout we wrote. A stale artifact is refused earlier (`base_revision_mismatch`, engine.py `_plan_checks`). `reorder_own_fields` and the `own` / `run_steps` plumbing became unused and are removed: engine.py is back to its state before round 1. The undo still leaves the restored field out of the Blueprint order until the next order write (README).
- Low: the runbook names the two refusals on a type the adapter made.
- Tests: slice 5 B file 63 (both H2 chains, a person's move after chain 1, a move and a move back; the round-1 test of the dropped comparison replaced). Both chain tests fail on 031e4d79 (scratch copy, `rejected`). Slice 5 A 41, erp_046 271, bpl_050 80, sec_022_review_followups_4 32 (622 subtests): pass.
- Enumeration (scratch script, simulated engine, real compiler): all 340 chains of 1 to 5 steps of add / remove / re-add (two places) / undo over `vat_number` and a new `zone`; at each, a later add planned, applied, order checked, undone, and on a fresh replay a person's move refused with nothing written. Fix: 0 refused with no person, 0 person moves let through. On 031e4d79: 9 refused with no person.
- Bench: not re-run. The round-1 bench run (27 tests, OK) predates this fix; its file hashes are of 031e4d79. CI runs the bench class again on the new head. No bench case added: the fix drops a comparison between two values the adapter holds (our stamp and the artifact's list), so a placement write now runs from layouts of ours that were refused before; the H2 chains are proven on the simulated engine only (the read-back after the write fails closed on a wrong order). The round-1 breakage check was not rerun; several of its breakages hit code this round removed.
