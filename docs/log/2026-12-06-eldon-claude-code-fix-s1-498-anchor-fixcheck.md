# Session log: fix-s1-498-anchor-fixcheck

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / opus-5-5
Plan IDs: GOV-089,GOV-097

## Summary
Fixed the partner's fix-check of 5b0f1fa9 on #498. N1: a flaky anchor no longer leaves a stale gap. N2: the chain is verified before a gap is anchored. N3: an engage lands whatever the anchor state. Medium 3: the anchor is read back after a write that raised. Low b: the target-bound release epoch was added to GOV-097. Tests were written first and seen failing.

Second-model security read found two lock-ups when the anchor takes a write then cannot be read back (engage re-sealed; refused write left the anchor ahead); both fixed with tests first. Not changed: reads pass during a known gap (intended); commits trust the anchored head without a full chain check (pre-existing, audit reads still catch it).

## Files touched
- services/control-plane/featureflags/store.py: `_chain_ok`, `_anchor_holds`, `_close_gap` verifies first and clears a stale gap, engage path never raises and never writes the anchor during a gap or disagreement, `_anchor_write` reads back.
- services/control-plane/tests/featureflags/test_flags_kill.py: flaky-anchor tests (scripted and 40 random sequences), gap-tamper test, engage with anchor ahead or unreadable, read-back tests.
- docs/security/money-kill-release.md: limits rewritten for the new behaviour; reconcile procedure with owner (two role holders).
- docs/PLAN.md: GOV-097 adds binding release proposals to the target's kill state.

## Decisions
- Reconcile owner named as the two on-call `restricted_role` holders (same pair as kill release); founders may change it.

## Tokens or cost
Unknown.

## Next step
Partner fix-check of this commit; GOV-097 for the persistent-store items.
