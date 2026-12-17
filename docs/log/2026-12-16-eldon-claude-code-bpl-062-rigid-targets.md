# Session log: bpl-062-rigid-targets

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-062

## Summary
The compiler now refuses an engine mapping that lets a Blueprint field or an adapter-written setting reach a rigid engine field, or whose concepts differ from the Blueprint's binding (engine-mapping.md 0.3.0 rules 8 and 9). Tier 3 (rigid zone).

## Files touched
- services/blueprint/compiler/rigid.py: new. CMP-MAP-009 (rigid or unknown target; scope keyed on concept records, `concepts`, the Blueprint's binding and child entries), CMP-MAP-010 (concepts differ from the binding or from the records the rigid list names; a bound concept with no entry), CMP-MAP-011 (adapter-written setting or adapter-owned field on a rigid or unknown target). Unknown records fail closed.
- services/blueprint/compiler/mapping.py: `check_mapping` runs the three checks.
- services/blueprint/tests/compiler/test_cmp_rigid_targets.py: new, written first (33 red before the code).
- services/blueprint/tests/compiler/cmp_helpers.py: `production_inputs` resolves the golden item (cost_price and selling_price to `unmapped` with reasons).
- services/blueprint/tests/compiler/test_cmp_modules_refused.py: the full-compile pin now shows CMP-MAP-010 first, then isolates CMP-ART-001.
- services/blueprint/tests/compiler_snapshots/snapshots/refusal--env-fixture-as-is-for-production.json: CMP-MAP-009 rows added for the golden item cost_price and selling_price and its via keys (intended).

## Decisions
- Golden-path cost_price -> Item valuation_rate (and selling_price via Item Price, unknown to the rigid list): `contracts/` was out of scope and five other suites compile the contract example in sandbox, so the compiler keeps the contract's dated exception, narrowed to that exact entity, field and target, a draft mapping, a non-production compile, no `concepts` and no Blueprint binding. Production refuses it; a verified mapping must move the two fields to `unmapped` (as the test inputs now do). Rejected: refusing it everywhere (breaks studio, operate and engine tests outside this PR's paths); an exception keyed on `mappingId` (spoofable).

## Delegated tasks
- Different-model review (Sonnet agent, read-only), 0 High, 3 Medium, 3 Low. Fixed: a `via` from an out-of-scope entry onto a known rigid field now refuses; `via.key` fields count as targets (the golden exception names its two key fields); an entity mapped twice refuses; a field `engineField` on a multi-record entry fails closed. Kept: a grandchild entry refuses as unknown (fails closed, no example has one); the exception tuple is keyed on the record, so ignoring `blueprintType` is harmless. Tests added for each fix.
- Advisor (Opus) was rate-limited at the approach checkpoint; the approach above was taken without it.

## Tokens or cost
Unknown.

## Next step
- Contract follow-ups (outside this PR's paths): engine-mapping.md rule 8 still says the compiler does not check a tenant's mapping; the golden-path example should move cost_price and selling_price to `unmapped` so the exception can be deleted (BPL-062).
- BPL-061: the compiled artifact carries concept ids; the adapter refuses an unknown concept.
