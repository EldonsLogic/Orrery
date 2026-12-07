# Session log: bpl-079-link-cycle-rebuild

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: BPL-079

## Summary
BPL-079 closes the ADR-0075 known limit using option "refuse the incremental close". When an incremental compile adds or retargets a Link on an existing entity and that Link closes a hard Link cycle the base did not have, the compile is now refused with `CMP-ART-007`, unless the target adapter states `features.splitLinkCycles`. The no-base rebuild (Studio) already refused this case, so the two compiles now agree. With the feature, both compile, both apply on the fake adapter, and both end with the same entities and fields.

## Files touched
- services/blueprint/compiler/steps.py: `closed_cycle_gate` and `_hard_edges`.
- services/blueprint/compiler/core.py: the gate runs on the forward side of an incremental compile.
- services/blueprint/tests/compiler/test_cmp_link_cycle_rebuild.py: new tests. They cover both compiles with and without the feature, a retargeted Link, a cycle through a new entity, and a cycle already in the base that does not block a later change.
- services/blueprint/tests/compiler/test_cmp_link_order.py: the existing incremental-close test now passes the feature, as the fake adapter states it.
- services/blueprint/README.md: the `CMP-ART-007` line.
- docs/PLAN.md: BPL-079 status.

## Tasks and results
- Implementation (this session): 2725 tests in services/blueprint/tests passed, run locally with Python 3.12.
- Advisor (Opus, read-only): no defects. It proved that every new cycle has a Link the gate flags or lies wholly among added entities. A 650-case random check found no false or missed refusals, and skipping the gate on the inverse is correct. Known exception: when the base already has a cycle, a later incremental change still compiles while its rebuild refuses. This is deliberate and covered by a test. The error pointers can differ (the incremental compile flags every new Link on the cycle), but both compiles refuse.

## Decisions
- The row allowed either fix. This session chose to refuse the incremental close. The alternative, making the no-base rebuild succeed without the feature, would send a split to an adapter that cannot plan, compensate or restore it (ADR-0075).

## Tokens or cost
Unknown.

## Next step
- The real adapter's support for `splitLinkCycles` stays with the partner (Q-722).
