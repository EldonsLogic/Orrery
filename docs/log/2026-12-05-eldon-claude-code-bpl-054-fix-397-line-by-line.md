# Session log: bpl-054-fix-397-line-by-line

Date: 2026-12-05
Author: eldon
Tool and model: claude-code (Opus 5.5)
Plan IDs: BPL-054

## Summary
Applied Eldon's line-by-line review of #397 (items 6, 11, 15, 17, 23, 24, 30, 39, 40, 48, 49) after merging main and the fixed BPL-053 branch (40c75176). Items 41, 42, 43, 45, 47 and 55 are the separate QA-022 follow-up and were not touched here.

## Files touched
- `contracts/engine-rigid-fields.json`: manufacturing concepts and records restored after #396 moved them out (item 18 of the #396 review), description keeps both sides; version 0.2.0 (item 15).
- `contracts/blueprint-modules.md`, `contracts/blueprint.schema.json`, `contracts/examples/blueprint-modules-minimal.json`: Subcontracting Receipt rule (a), BPL-060 before BPL-061 (items 6, 11, 17); 0.7.0 changelog names the 0.2.0 bump (item 15).
- `contracts/README.md`: model-call row from main, rigid list row at 0.2.0.
- `docs/PLAN.md`: BPL-060 title "CRM, projects and manufacturing modules" and the receipt validator check (items 6, 24); merge keeps BPL-053 and BPL-054 in the Depends of BPL-060 to BPL-062.
- `docs/open-questions.md`: Q-692 back in place (item 40); Q-700 lists `BP-MOD-001` to `BP-MOD-004` and the whole-module compliance class (item 39).
- `services/blueprint/diff/README.md`, `bpdiff/classify.py`, `tests/diff/test_bpdiff_classify.py`: rule 5 no longer claims a whole projects or manufacturing module or the `modules` object (rule 2 wins); test rows for add and replace of the whole `modules` object (items 48, 49).
- `contracts/tests/test_blueprint_modules.py`: pins the item 6 rule across doc, schema, example and BPL-060.
- `docs/log/2026-11-27-eldon-claude-code-crm-blueprint-review-fixes.md`: back to its merged state on main (item 30); its "#397 review fixes" section moves here, below.

## #397 review fixes (BPL-054, at a9ffd037: 1 High, 5 Medium, 3 Low; moved from the CRM review-fixes log, item 30)
- H1: Stock Entry named component-only, Tier 3, human floor on submit and cancel; work order and job card wording corrected (schema rule, contract doc, test).
- M2: eight valuation-shaping engine settings listed with pinned defaults read from the v15.124.5 doctype JSON (2026-11-27); component sets and locks them; Tier 3 with accountant sign-off in BPL-058; Q-702 updated.
- M3: bpdiff: `bom`, `operations`, `materialTransfer`, `batchFromWorkOrder`, `subcontracting` are `compliance`; concept unbind or rebind `destructive` (generic since #395).
- M4: rigid list gains Work Order `skip_transfer`, `from_wip_warehouse`, `use_multi_level_bom`, BOM `transfer_material_against`, `is_default`, `currency`, the subcontracting warehouses and Item `standard_rate`, with tests.
- M5: Subcontracting Order needs a purchase order from a listed purchasing component (contract text; check in BPL-060).
- M6: BPL-061 and BPL-062 cover manufacturing, the switch mappings and the rigid list in `compiler/mapping.py`.
- Lows: `manufacturing.item` is a shared concept (`core.item.entities`); changelog corrected; sources cited.

## Decisions
- Item 6: rule (a). Blueprint roles are human job functions, BPL-058 already reads "Subcontracting Receipt posting with the human floor on submit and cancel", and the example already granted `submit`; no contradiction found. The owner example now holds `submit` and `cancel`.
- Item 49: a whole `modules` object (and a whole projects or manufacturing module) is `compliance` only. Compliance review is the stricter team review and sees the whole block, role lists included, so no second `access` op. Emitting both would break the `touchesAccess == counts.access` invariant pinned in `test_bpdiff_props.py`, outside this PR's paths.

## Tokens or cost
Unknown.

## Next step
Partner confirms the BPL-058 wording on #397 (item 23); QA-022 follow-up PR (items 41-55 subset) runs in its own session.

## Re-check fixes (2026-12-05, later)
- Partner round-3 Medium (R4/R2): the Subcontracting Receipt role grant authorizes initiation only; `blueprint-modules.md`, the schema Manufacturing rule and BPL-058 now say the action-policy table applies on top (submit R2, cancel of a posted receipt R4 with a second eligible human and step-up). Pinned by `test_subcontracting_receipt_role_grant_is_not_the_whole_posting_policy`.
- `engine-rigid-fields.json` description now says the manufacturing record types are in the file (BPL-058 confirms on a bench). Pinned by a test.
- Item 23: BPL-058 wording stated on the PR for the partner's confirmation; still open.
