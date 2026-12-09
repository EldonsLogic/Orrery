# Session log: bpl-035-mapping-rules-all-examples

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: BPL-035

## Summary
The completeness and computed-authority tests now run over every engine-mapping example (golden path and purchasing), engine-mapping.md states both as general rules 6 and 7, and BPL-035 is done. Both examples already pass; planted violations in the golden-path example (a dropped unmapped entry, a computed field with non-engine authority) make the new tests fail.

## Files touched
- services/blueprint/tests/test_engine_mapping.py: two tests parametrised over every example
- contracts/engine-mapping.md: rules 6 (completeness) and 7 (computed authority)
- docs/PLAN.md: BPL-035 done

## Decisions
- None.

## Tokens or cost
Unknown.

## Next step
Bench discount checks stay with ERP-021 and ERP-022.
