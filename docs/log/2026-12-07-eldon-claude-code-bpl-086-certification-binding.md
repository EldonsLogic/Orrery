# Session log: bpl-086-certification-binding

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-086

## Summary
Q-297 contract and compiler half: compiled artifacts and the adapter contract move to 0.3.0, every component carries its certification level and manifest digest, the fake adapter refuses an ineligible artifact (`component_not_eligible`), and registry admission refuses an owner listed as reviewer (REG-011). Tier 3 (contracts): ADR-0101.

## Overlap check
- `gh pr list --state all --search BPL-086`: none. #571 (merged) only proposed the row and asked Eldon to accept it; doing the row is that acceptance. #572 (partner, GOV-055) adds the same owner-not-reviewer rule as a CI script and leaves admission to this row: no overlap.

## Files touched
- contracts/compiled-artifact.schema.json: 0.3.0 (`certificationLevel`, `manifestDigest` required in 0.3.0, absent before; derived reorders allowed); `$id` refs in the four request schemas.
- contracts/engine-adapter.md: 0.3.0; 4.3 pairing for 0.3; new 4.4 eligibility; error row; 9.1 hash is not authentication; ADP-C-074, ADP-C-075; changes entry. error.schema.json: `component_not_eligible`.
- contracts/examples/compiled-artifact-v0-3-*.json: new 0.3.0 samples derived from the unchanged 0.1.0 samples plus the fixture registry (test pins the derivation).
- services/blueprint/registry: `manifest_digest`, `ELIGIBLE_LEVELS` (one definition each), REG-011 admission rule.
- services/blueprint/compiler: `artifact_schemas` (the target adapter's artifactSchemaVersions): production always bound (0.3.0), refused for an adapter without 0.3.0 (CMP-ART-008); sandbox bound when the adapter lists 0.3.0, else the old shape. Forward and inverse alike.
- services/blueprint/adapter/fake.py, testkit.py: lists 0.3; eligibility check after integrity and target; unknown site class refuses pre-binding artifacts too; `require_binding` flag.
- services/blueprint/README.md, contracts/README.md: REG-011, CMP-ART-008, version rows.
- Tests: tests/adapter/test_adp_binding.py, tests/compiler/test_cmp_binding.py, registry admission; production snapshot test compares all but `artifactSchema` and the bound components. Sandbox golden and snapshot unchanged.

## Decisions
- ADR-0101 (Proposed). Advisor (Opus) consulted before the approach: version cut-over 0.3.0 rather than optional fields; keep the 0.1.0 samples for the partner's real adapter (0.1 only) and add 0.3.0 samples; fake keeps pre-binding artifacts on production unless `require_binding` (ADP-C-075 is SHOULD now, MUST for the real adapter from ERP-046).
- Row text says "example artifacts regenerated": done as "0.3.0 samples added, 0.1.0 kept until ERP-046" (ADR-0101 point 7); stated in the PR.

## Reviews
- Opus advisor before the approach (versioning, samples, eligibility table) and before done. Its pre-done High: always emitting 0.3.0 broke the partner's offline CI tests that compile in sandbox and feed the real adapter (0.1 only: test_bpl_008 test_06, test_bpl_027 test_06/06c/06d, test_bpl_033 slice 1). Fixed with `artifact_schemas` (above); those tests now pass locally. Mediums fixed: log filled, contracts README version row; Lows fixed: unknown site class with pre-binding artifact, specific assertion for the Blueprint-level refusal, REG-011 in the README, error.schema `$id` noted in the changelog. Not done: Studio hint for `component_not_eligible` (Studio compiles sandbox without 0.3.0, so cannot hit it; Arabic copy needs native review).
- RULES 42 different-model security review (Claude Sonnet 5.5; author Opus 5.5): no blocking defect. Fixed: Medium REG-011 bypass by a trailing newline in a login (schema `pattern` uses `re.search`; admission now requires the exact charset, REG-001 otherwise, test added); Low duplicate component ids now refused by the fake (`invalid_request`); Low unknown site class refuses a bound artifact without components; contract 4.4 states the listed-components scope. Medium 2 (unbound artifacts accepted on production by default until ERP-046) is recorded in ADR-0101 Security as a go-live precondition: ERP-046 before any production site. Its log finding was against an earlier snapshot.

## Security review
- Content hash is self-computed and signature is null: a forged level with a recomputed hash is not caught (ADR-0101 Security, contract 4.4 and 9.1). Closes with signing or a trusted-registry digest check (ERP-046 records it).
- Refusal details carry only a pointer (no level or digest oracle); tested.
- Levels come from the resolved registry manifest; a level in the Blueprint is refused by the validator; tested.

## Tests
- services/blueprint/tests: 2826 passed (2787 before). contracts/tests + services/studio/tests: 422 passed.
- Partner-lane offline engine tests that use the compiler (test_bpl_008, test_bpl_027, test_bpl_033 slice 1): 25 passed, 10 skipped (bench).
- check_contracts, check_docs, check_repo_hygiene, check_lanes --base origin/main, check_plan_independence, check_component_reviewers: OK.
- evals/tests/test_e2e_rehearsal.py: 22 passed alone; 4 fail only when run in one process with services/operate/tests/channels, identically on unmodified main (pre-existing ordering issue, not this change).

## Tokens or cost
Unknown.

## Next step
- ERP-046 (partner): real adapter speaks 0.3, applies 4.4, refuses pre-binding artifacts on production, moves or retires the 0.1.0 samples.
- Partner Tier 3 review of ADR-0101 and the contract change; Eldon line-by-line.

## Round 2: Eldon's line-by-line (34 items at 98716638, 4 changes requested)
- Item 10: new conformance case ADP-C-076 (duplicate or unsorted `components` ids, forward or inverse, give `invalid_request` before any level, on all four operations); 4.4 states the check order; the fake now checks ids of both parts before any level; 32 parametrised tests.
- Item 16: ERP-046 row says it passes ADP-C-074 to ADP-C-076 and is done before any production site goes live; risk R-036 records the pre-binding downgrade path; ADR-0101 point 7 now says the 0.3.0 samples are the 0.1.0 samples bound and resealed by `bind()`, not compiler output. The ERP-046 row edit is a wording addition to the partner's todo row, asked for by Eldon's review; partner reviews it in this PR.
- Item 25: compiled-artifact `compiler` description adds "same component manifests" and "same artifactSchema" (0.1.0 sample bytes unchanged).
- Item 29: `Registry.__init__` deep-copies admitted manifests; test shows a caller's later edit changes neither level nor digest.
- Advisor (Opus) before done: R-035 clashed with open #472, renumbered R-036; ERP-046 row names the ADP-C cases; schema wording covers re-certified manifests; 4.4 check order stated. All fixed.
- Tests: services/blueprint/tests 2991 passed; contracts/tests 347 passed; check_contracts, check_component_reviewers, check_docs, check_repo_hygiene, check_plan_independence, check_lanes OK.
