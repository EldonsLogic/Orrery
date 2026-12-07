# Session log: dsc-031-contract-text-fixes

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-031,BPL-084

## Summary
DSC-031: business-operations 0.2.0 refuses every Unicode default-ignorable code point (Unicode 18.0.0, pinned) in untrusted text: the schema in the Basic Multilingual Plane, the engine side for all; vector BO-C-050, eight invalid examples, an exhaustive test. BPL-084: a conformance test pairs each clause of the simulated to live row in `contracts/build-states.md` with the machine check that enforces it (the text and ADR-0098 came with PR #505). Task from the coordinator (SMALL-NOW PR 1).

## Files touched
- `contracts/business-operations.md`, `.schema.json`, `-conformance.json`: section 5 rule, pattern, 0.2.0, BO-C-050; BO-C-017 now sends 0.3.0
- `contracts/examples/**/business-operations-*.json`: contractVersion 0.2.0; eight new `invalid/business-operations-default-ignorable-*.json`
- `contracts/tests/test_business_operations_contract.py`: pinned DEFAULT_IGNORABLE table, `_bad_text`, two tests
- `services/blueprint/tests/build_state/test_bs_contract_text.py`: BPL-084 conformance test
- `docs/decisions/ADR-0100-*.md`, `INDEX.md`, `contracts/README.md`, `docs/PLAN.md` (DSC-031 done, BPL-084 added as done)

## Decisions
- [ADR-0100](../decisions/ADR-0100-business-operations-default-ignorable-refusal.md): no exceptions to the property; supplementary ranges refused only on the engine side because a portable schema pattern cannot express them.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Tier 3: Eldon line-by-line and partner review. Mutation checks: the old schema fails 9 tests, the old `_bad_text` fails 2.

## Advisor review (Claude Sonnet 5.5, read-only)
No High findings. The table equals Unicode 18.0.0 (4174 code points). The BMP pattern has no gaps and is portable. Fixed: README version cell 0.2.0 (M1); schema `service` description 0.2.0 (L2); the BPL-084 test now asserts specific codes (BS-003 wrong actor, BS-006 missing sign-off) and each cutover check plus an extra check (M4, M5); the docstring names the clauses the machine does not hold (L6). Left as is: `docs/architecture/record-ownership.md:49` says "contract 0.1.0 has no such operation", which is still true and outside this row's paths (L3); exact-substring text checks are brittle by design (L7).
