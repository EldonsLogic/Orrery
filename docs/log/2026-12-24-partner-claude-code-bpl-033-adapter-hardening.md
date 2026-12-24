# Session log: bpl-033-adapter-hardening

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (builder sub-agent of the coordinator)
Plan IDs: BPL-033

## Summary
BPL-033 slice 1: the real engine adapter now refuses, with a clear code, four things it used to apply in part while ignoring the rest without saying so. It also writes engine member Users only after the store's checks pass.

## What was open, checked against main at 413588350
- Inline relations on `entity.add`: open. The backend reads only `fields`, so the trading fixture's child tables applied "ok" with no relation. Fixed in this slice for entities with no mapping (credit_note, sales_quote, stock_transfer: refused). On mapped built-in types (sales_order.lines, price_list.lines and the rest) the behaviour stays the same. The contract conformance case ADP-C-034 applies the contract sample's `sales_order.lines -> item`, so refusing it there breaks a contract-tested step. It needs Eldon's contract answer (see the result).
- `stock_on_hand`: open, and worse than "not defined". A report with no `entity` was put on Sales Order (`defn.get("entity") or "sales_order"`). Fixed in this slice (refused). The metric binding itself (`metrics[].ref`, ignored for every report) is a later slice and needs a mapping entry.
- `attachment`: on a mapped entity, refused (`unsupported_value_type`) as before. On an entity with no mapping, the field was dropped without a word and the type created without it. Fixed in this slice (refused). Real support is a later slice.
- `sync_members` state copy: already fixed in aa8849d (compare-and-set copy from the store, repaired by the next sweep). A sharper defect was still open: engine Users were committed before the store's key and version checks, so a lost key left Users and their roles that the store rolled back. Fixed in this slice.
- Undo cases (#402 body), caller-permission checks, broader live read-back: still open, later slices.
- Live bench re-run: BPL-042 has its own row for a real-bench run of the BPL-033 changes; not duplicated here.

## Changes
- `adapter/frappe_backend.py`: `unbuilt_definition_reason` refuses these with `unsupported_value_type`: inline relations on an entity with no mapping, an entity field type with no engine type, a `relation.add` that is not one reference, and a report with no entity. The check runs at readiness (before any write) and on the execute path.
- `adapter/engine.py`: plan blocks the same steps, so a plan never promises what apply refuses. `sync_members` writes engine Users last, after both compare-and-set checks.
- Tests: new `test_bpl_033_nothing_ignored.py`.
  - `test_bpl_027_fixture_real_adapter.py`: a new `without_unbuilt` helper, applied in `apply_ready` and in `test_bpl_008` test_06, drops in memory the relations on unmapped entities and the report with no entity.
  - `test_sec_022_review_followups_2` and `_4`: the relation kind `many_to_one`, which is not a schema value, became `reference`. Two plan controls (an inline relation on an unmapped type, a report with no entity) now expect `blocked` on the engine adapter and `ok` in memory.
  - `test_sec_022_review_followups_5`: its report fixture names an entity.
  - `test_erp_026_pr126_review_fixes` (MariaDB lost-lease case): the other worker now recovers the key just before the key check rather than from inside the engine call. The old placement deadlocks with itself under the new order. Run on a throwaway MariaDB 11.4 container (`bpl033-mariadb`, removed afterwards): 66 of 66 pass; the old test fails on the new code.

## Decisions
- Refuse rather than materialise inline relations: engine-adapter.md 9.3 item 4 says no adapter creates them. Founder card in the result: the trading fixture's three unmapped child tables (credit_note, sales_quote, stock_transfer) now refuse on the real adapter until it builds child tables (a 0.4.0 detached child-table `relation.add` is refused too).

## Tokens or cost
Not measured.

## Next step
BPL-033 slice 2 (undo cases from #402, report metric binding or refusal, relation.add on a new type), then slice 3 (caller-permission bench checks). See the result file for the slice plan.

## Commits and pull request (coordinator 223, Claude Opus 5.6)
- Committed the slice as written (74c58f64e). This commit names the new test file in `.github/workflows/tests.yml`: CI runs only the files listed there.
- Founder card above: kept as option 1, refuse (coordinator's choice under the partner's overnight delegation, to confirm in the morning).
- Next: round 1 and the RULES 42 security review by Claude Sonnet 5.5, then Eldon's line-by-line review.

## Fix round 1 (coordinator 224, Claude Opus 5.5 fixer; review by Claude Sonnet 5.5 at 1fa7505c)
No review by Eldon on #917 when the round started.
- High 1 (an undo could be refused half way): fixed. During compensation only, the backend may put back a definition it would refuse to add today, when the stored inverse's add or upsert restores, on the same pointer, exactly the definition the site held before the step it undoes (a copy taken before each step). The grant (`FrappeRuntimeBackend.restoring`) is bound to the backend, the thread and the step object; it skips only that one refusal; readiness and plan never honour it. A different stored definition is refused and the run ends in `recovery_required`. A rollback that needs such a restore is a new plan and is refused before any write (`rejected`, `unsupported_value_type`).
- Low 4: `field.add` with `attachment`, an unknown type or a non-text type is refused at readiness and execute; docstring corrected. Low 5 and 7: only the double `unbuilt(step)` call fixed; the rest goes to slices 2 and 3. Low 6: tests added (report entity `""` and `0`, non-list relations, plan level for relation and report, the raw trading fixture, the MariaDB "no engine User" check).
- Medium 2 and 3, Low 8: PR text.
- Tests: new module 18 of 18 (engine report and relation field read back after undo); 15 related modules 284 passed (25 skipped); conformance 385 and 385; MariaDB job modules 66 of 66 on a throwaway container `c224-bpl033-mariadb` (removed). 13 scratch-copy breaks, all caught.

## Fix round 2 (coordinator 226, Claude Opus 5.5 fixer; Eldon's line-by-line review and our round 2 at e12e2fa0)
Last fix round. Eldon's six changes and our round 2 findings New 1 and New 2.
- Correction to the text above: the reference is engine-adapter.md 9.4 item 4 (9.3 has no items), and ADP-C-034 is about plan tokens; it does not depend on the contract sample's list.
- Change 1 (undo): Eldon's design taken, round 1's grant removed (`restoring`, the pre-step copy, `undo_may_restore`). The plan skips the refusal only for a restore of what the record retained (equal definition); the backend lets such a step through only when the engine still holds the element, read on the engine: an own type the adapter made (`entity.add` writes nothing) or a report with no entity held disabled on its old type (`report.upsert` only enables it, never deploys). Two tightenings: a forward that replaces a report the record holds with no entity is refused at plan (its undo could not be built, so a later failure would lock the site), and compensation fails closed when the stored inverse's definition differs from what the record retained. Why his: it is less code, a rollback after a finished apply now works on new and legacy sites, and it never writes what the engine did not hold (our New 1). New 2 is moot (no grant).
- Change 2: `relation.set_property` of `/cardinality` or `/kind` is refused, and so is `relation.quarantine` of a relation that is not one reference (judged on the record's element at plan); checked at plan for `.quarantine`, `.disable` and `set_property`, at readiness and on execute. Removing a list (the trading template's `purchase_order.lines` among them) is now refused before any write. Removing a reference the engine holds no field for (an inline reference on a mapped type) is refused at readiness and execute: hiding it would write property setters for a missing field, and its undo would add a Link field the engine never held (New 1 for a reference).
- Change 3: `test_bpl_027_fixture_real_adapter.py` test_01 expects, in this order, `/entities/credit_note`, `/entities/purchase_invoice`, `/entities/sales_quote`, `/entities/stock_transfer`, `/reports/stock_on_hand` (an offline twin checks the same order). The bench run was red at e12e2fa0; a green run is needed before merge.
- Change 4: `sync_members` rolls back and re-raises around the engine loop.
- Change 5: `field.add` with `attachment` stays refused (met in round 1).
- Change 6, steps that are still answered "applied" with nothing written, older than this PR (Eldon's list): `field.set_property` of `/maxLength`, `/min`, `/max` and `/visibleToRoles`, `relation.set_property` of `/target`, `onDelete` on `relation.add`, and an invented list on a mapped type.
- Tests: new module 38 of 38; the CI group of four BPL-033 modules 91 passed; 27 related modules one by one, all pass (run all in one process they interfere with each other, at e12e2fa0 too); conformance 385 and 385. 24 scratch-copy breaks, all caught. Not run: real bench (CI), MariaDB job.

## Fix round 3 (coordinator 231, Claude Opus 5.5 fixer; Eldon's line-by-line review at 72b2a2e9)
One short push with Eldon's last two changes; his other items are accepted.
- D3 (High): compensation now runs the undo with the definition the site put aside (`retained["definition"]`) instead of stopping when the stored inverse differs from it. A change of only `provenance` never reaches the site, so the two differ after an ordinary correction by the owner, and removing that element with a later failing step locked the site. Every execute check still runs on that definition (protected type, the engine-state pass, role identity, unique or index, link targets), the record already put back the same one, and the export hash is still compared with the one before the apply. The stored inverse gets no definition check at plan, so nothing is skipped. Tests: the converted case (another entity in the stored inverse: `compensated`, the report enabled again on Sales Order, nothing on Customer) and a `provenance`-only change (`compensated`, the engine ran the retained definition, site `ready`).
- D5: `field.set_property` of `/type` to a type with no engine type (for example `attachment`; also a step with no `after`) is refused at plan, readiness and execute, before any write. A known type is not refused.
- PR text: point 4 corrected; "Effect to know" also names the purchase invoice's attachment field and the unique customer and supplier codes (Q-603).
- Seen while testing, not changed: undoing the removal of a mapped built-in type (`entity.quarantine` of `customer`, then `entity.add` back) leaves three property setters at their default values (`hidden`, `reqd`, `read_only` set to 0) that were not there before. It happens with an equal definition too, so it is older than D3; the export hash does not see it.

### For the next slice (Eldon's D21)
More steps answer "applied" and write nothing: for a field, `/type`, `/precision`, `/computed` and `/labels`; for a relation, `/labels` and `/onDelete`. Also, found while testing D5 and not changed (for Eldon to decide): on a legacy site where an earlier `/type` change to `attachment` was applied (it wrote nothing), an approved forward that changes it back, followed by a failing step, now ends in `recovery_required`: its undo sets `/type` to `attachment` again and D5 refuses it. Before D5 the same run was `compensated` (probed on the simulated engine). A fix could block such a forward at plan, as a replace of a no-entity report is. The same legacy field, removed and then restored by compensation, may lock too (its `field.add` restore with `attachment` has no engine-state pass; not probed, older than this round).
