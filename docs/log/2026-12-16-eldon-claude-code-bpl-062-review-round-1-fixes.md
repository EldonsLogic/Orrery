# Session log: bpl-062-review-round-1-fixes

Date: 2026-12-16
Author: eldon
Tool and model: Claude Code, Claude Opus 5.5 (worker sub-agent of the coordinator); advisor Opus 5.5, 1 call; security review Claude Sonnet (one pass)
Plan IDs: BPL-062

## Prompt and brief (ADR-0031 condition 4)
Coordinator brief, verbatim except local paths: "PR: #747 (BPL-062). Type: Tier 3. Task: sayegh9 requested changes at 8b52aa39; head is now 287d09cf (a CI test-input fix). Check which findings are still open at head and fix them inside this PR on its own branch. Done when: each finding is fixed or answered with evidence, tests for changed code pass, pushed if anything changed, a short reply table is in your result file. Change only: files already in this PR, plus a new session log if AGENTS.md needs one. Follow AGENTS.md and docs/RULES.md. You may commit and push this PR's branch and update the PR. Never push main, force-push, merge, or post a review or comment. NO new plan rows. Never start Docker. Run an in-session security review (one pass, different model) before pushing. You may call the advisor once."
The earlier sessions' briefs (c07459b9, 8b52aa39, 287d09cf) were not kept; their logs name the tool as "claude" without a model version. That gap stays recorded here rather than guessed.

## Summary
Round-1 review (Fable for sayegh9) fixes in services/blueprint/compiler/rigid.py:
- H2/H3: a row type the list knows is checked through every parent that lists it, whatever parent is named; under a known record every row type of that record counts, whatever the row label; a row label is known only if the list names it under that record (plus CRM Note under Lead and Opportunity).
- M1: engine field names must fully match `^[a-z][a-z0-9_]*$`; record and row names with hidden or irregular characters, or matching a listed name only after ignoring case and spaces, are refused (targets and settings).
- M2: parent.engineField, engineRows[].engineField and asRowsOf.engineField are targets on the record holding the table.
- M3: a parent with no mapping entry, and a child entry with no parent, are refused.
- M4: one test per scope and exception guard; 43 single-guard mutations run in a scratch copy, all now fail a test.
- L1: setting paths resolve against contracts/blueprint.schema.json module blocks. L3: docstring aligned. L4: one issue per mapped field; no "None." record label.
- Security review (Sonnet) found a trailing newline passing the field regex (`match` with `$`) and a child field's engineRow being ignored; both fixed with tests.
H1 was already fixed at 287d09cf. Snapshot refusal--env-fixture-as-is-for-production regenerated with UPDATE_SNAPSHOTS=1 (one issue per field).

## Files touched
- services/blueprint/compiler/rigid.py
- services/blueprint/tests/compiler/test_cmp_rigid_targets.py
- services/blueprint/tests/compiler_snapshots/snapshots/refusal--env-fixture-as-is-for-production.json

## Decisions
- None new. Open, outside this PR's files: L2 (contracts/engine-mapping.md rule 8 text and ADR-0121 Consequences; the ADR is accepted, so a superseding note), the `_rigid` helper in services/blueprint/tests/test_engine_mapping_modules.py (same label hole as H3), marketingAudience.consent.engineFlags not checked against the rigid list (security review, Medium), L5 question for Eldon (refuse ledger records outright?).

## Tokens or cost
Unknown.

## Next step
Fresh re-review by the partner side; the partner's line-by-line (ADR-0031 condition 2) is still owed. engine-image-vulnerabilities and the main-branch ERP-034 python-tests failures are outside this PR.

## Second pass (same session, coordinator follow-up)
Brief, verbatim: "Fix in this PR, files outside the current diff allowed: the `_rigid` row-label hole in test_engine_mapping_modules.py, `marketingAudience.consent.engineFlags` not checked against the rigid list, and the stale contract text (L2). Do not edit accepted ADR-0121; add a superseding ADR only if the repo rules require it, else answer it in the reply table. No new plan rows; same rules, in-session security review by a different model before pushing."
- rigid.py `check_engine_flags`: consent engineFlags only Lead or Contact `unsubscribed` (CMP-MAP-011), as engine-mapping.md Marketing states.
- test_engine_mapping_modules.py `_rigid`: a row is known only where the list names it under that record (plus CRM Note under Lead and Opportunity); every row type of a known record counts. Three new cases fail on the old helper.
- contracts/engine-mapping.md 0.3.1 (patch): rules 8 and 9, "How a concept reaches the adapter" and Marketing now say what the compiler refuses.
- ADR-0121 not edited: its status is Proposed, and its "still owed under BPL-062" consequence is work now done, not a changed decision, so RULES 14 needs no superseding ADR.
- Security review 2 (Sonnet): `_rigid` used `if row:` (empty label slipped through) and the contract over-claimed what the example test checks; both fixed.
