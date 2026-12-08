# Session log: fix-587-round-1

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-031,BPL-084

## Summary
Fixed the partner's round-1 findings on PR #587 (M1 to M3, L1 to L8; M4 was fixed earlier) and merged main.

## Files touched
- contracts/tests/test_business_operations_contract.py: Cf pinned at Unicode 18.0.0 (`FORMAT_CF`, 170 code points from DerivedGeneralCategory.txt) in place of `unicodedata`; "Known limit" notes removed; exhaustive tests assert totals (4174, 170) and sorted non-overlapping ranges; new tests over every Cf code point and for the BO-C-050 note and engine-only Cf vectors (M1, M2, L1).
- contracts/business-operations-conformance.json: BO-C-050 adds U+110BD, U+13430, U+1343F (Cf only since Unicode 15.0.0, so a runtime with stale tables fails a vector) and two `reconcile_unknown` steps with a refused `note` (U+FE0F schema, U+E0100 engine `/note`); BO-C-017 adds a 0.1.0 step; raw invisible characters written as escapes; description names DSC-031 and ADR-0100 (M1, M2, L2, L4, L6).
- contracts/examples/invalid/business-operations-bidi-in-bank-text.json: U+061C as an escape (L6).
- contracts/business-operations.md: Plan IDs and Decision lines name DSC-031 and ADR-0100; section 5 cites DerivedGeneralCategory.txt; section 10 BO-C-017 and BO-C-050 text; open question 9 on U+00AD and U+FE0F (M1, L3, L4).
- contracts/business-operations.schema.json: description names DSC-031 and ADR-0100 (L4).
- docs/architecture/record-ownership.md: three "contract 0.1.0" now 0.2.0 (L5).
- services/blueprint/tests/build_state/test_bs_contract_text.py: asserts detail `blocks_production` as well as BS-006 (L8).

## Decisions
- M3: proposed merge order #587 first (keeps 0.2.0 and BO-C-050), then #601 becomes 0.3.0 and renumbers its BO-C-050 to BO-C-052 as BO-C-051 to BO-C-053. Stated in both PR descriptions (#601 is Eldon's PR too). #601 also edits docs/architecture/record-ownership.md, so expect a small merge there.
- M1 optional part (BMP Cf in the schema pattern) not taken: scope kept to the reviewer's required fix.

## Tokens or cost
Unknown.

## Next step
Partner re-review and formal approval of #587 (Tier 3 line-by-line done at 48f8f25d).
