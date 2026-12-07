# Session log: plan-doing-sweep

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5 (four Sonnet checkers, one batch each)
Plan IDs: SEC-030,BPL-051,WEB-030,BPL-053,DSC-025,BPL-071,GOV-085,WEB-019,DSC-027,BPL-067,GOV-075

## Summary
Checked all 36 Eldon-lane `doing` rows in docs/PLAN.md against their acceptance text and main at 14cb0284. Result: 11 DONE (flipped here), 4 NEARLY, 21 OPEN, 0 STALE. The 24 partner-lane `doing` rows were not checked or edited.

## Evidence per flipped row (all merged on main)
- SEC-030: #507. `services/control-plane/auditstore/{ports,fake,conformance}.py`. Conformance suite against the fake: `services/control-plane/tests/auditstore/`. Tamper, removal and reorder cases at `conformance.py:276-326`.
- BPL-051: #391. `contracts/engine-adapter.md` 0.2.1 (`splitLinkCycles` :77, 5.6.3 :143, 9.4 :252), `contracts/engine-builtin-entities.json`, ADR-0075. Tests: `services/blueprint/tests/compiler/test_cmp_link_order.py`, `test_cmp_link_cycle_split.py`.
- WEB-030: #466. CSP in `web/marketing/vercel.json`, tested by `csp.test.ts`. Named-colour refusal at `web/scripts/check-tokens-only.mjs:13,22`. Resolver in `services/blueprint/tokens/resolver.py` (`test_tkn_resolver.py`). Studio sandbox-only check at `services/studio/session.py:312-329` (`test_studio_sandbox_only.py`). Approval card: `web/app/src/components/chat/Cards.tsx`. Licence register at `docs/legal/licence-register.md:40`. The leftovers are carried by WEB-053.
- BPL-053: #396. `contracts/blueprint-modules.md` and the schema. BP-MOD-001..003 in `services/blueprint/validator/rules_modules.py` (`tests/test_modules.py`). bpdiff rows in `diff/bpdiff/classify.py`.
- DSC-025: #409. `contracts/connector-email.md` and schema with examples; ADR-0081 (the row asks for a contract and ADR only).
- BPL-071: #505. Approved by the partner after Eldon's line-by-line review (Tier 3). Tests: `test_quote_bpl071_kinds.py`, `test_oa_bpl071_kinds.py`, `test_cr_bpl071_kinds.py`, `test_bs_blocks_production.py`.
- GOV-085: #458. `docs/architecture/module-expansion.md` plus pointers. ADR-0076 Accepted (#557). Both named follow-ups merged: DSC-027 (#513) and GOV-087 (#534).
- WEB-019: #485. `web/app/package.json:6` runs `copy-design-system.mjs` after the build, so `/design-system/` is served on the preview project.
- DSC-027: #513, approved by the partner. `contracts/business-operations.md`, schema and conformance fixtures. ADR-0089 stays Proposed, as the row says.
- BPL-067: #509, approved by the partner. Manifest in `services/blueprint/module_template/`, screen in `web/app/src/modules/_template/`, eval stub in `evals/sets/module_template/`, `exit-checklist.md`. ADR-0076 status is Accepted; partner concurrence is still noted as pending in its header.
- GOV-075: #371, approved twice by the partner. Answers in `docs/open-questions.md`; log `2026-11-26-eldon-claude-code-gov-075-engineering-answers.md`. The follow-up rows exist.

Local re-run on this branch: 655 tests passed (the row test files above plus module_template) and 347 passed in `contracts/tests`.

## Not flipped
- NEARLY: GOV-087 (founders accept ADR-0096), BPL-035 (completeness tests over every example and a general rule in engine-mapping.md), QA-026 (required check and web.yml path filter), GOV-065 (ADR-0062 to Accepted and the INDEX row).
- OPEN (21): LEG-002, LEG-003, LEG-006, LEG-018, SEC-009, BPL-017, OPR-006, OPR-013, OPR-015, BRD-008, BRD-016, WEB-009, QA-009, QA-014, QA-018, GOV-080, CMP-050, WEB-029, WEB-042, WEB-043, WEB-050.

## Files touched
- docs/PLAN.md: Status cell of the 11 rows above, doing to done. Item text unchanged.

## Decisions
- None. No STALE rows were found, so nothing was marked superseded.

## Tokens or cost
Unknown.

## Next step
Dispatch the four NEARLY rows: GOV-065 and QA-026 need Haiku, BPL-035 Sonnet, and GOV-087 waits on founder acceptance of ADR-0096.
