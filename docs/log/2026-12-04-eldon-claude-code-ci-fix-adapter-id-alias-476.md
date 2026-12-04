# Session log: ci-fix-adapter-id-alias-476

Date: 2026-12-04
Author: eldon
Tool and model: claude-code
Plan IDs: BPL-047

## Summary
Fixed python-tests on #476 (option B, chosen by Eldon): `change_engine` is now the canonical adapter id and `frappe` stays accepted as a legacy alias until ADR-0086 is Accepted. The pymysql ModuleNotFound in the CI log was a cascade from the earlier failure, not a defect.

Cross-lane: approved by eldon (2026-12-04, typed in this session)
Cross-lane: approved by partner (relayed by eldon, 2026-12-04; Sam not yet asked)

## Files touched
- apps/engine/change_engine/change_engine/adapter/engine.py: ADAPTER_ID change_engine, LEGACY_ADAPTER_IDS frappe, both accepted
- apps/engine/change_engine/change_engine/tests/test_bpl_012_engine_adapter.py: capabilities adapterId is change_engine
- services/discovery/gap_analysis/tests/test_gap.py: engine_incompatible case uses an explicitly different adapter

## Decisions
- Alias recorded in code; ADR-0086 (Proposed) should state when to drop the legacy id.

## Tokens or cost
Unknown or approximate, if known.

## Next step
Add the alias and its removal condition to ADR-0086 (BPL-047). Tier 3: line-by-line review by Eldon.
