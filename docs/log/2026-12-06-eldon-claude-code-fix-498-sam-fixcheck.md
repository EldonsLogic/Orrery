# Session log: fix-498-sam-fixcheck

Date: 2026-12-06
Author: eldon
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: GOV-089

## Summary
Fixed the code findings of Sam's fix-check on #498 at 20549829: N2 (the apply block sat between the anchor write and the append, so a raise there left the anchor ahead of the log) and N3 (an interrupt in the proposal record write left a live proposal holding a release slot). Documented N1's behaviour in the honest limits.

## Files touched
- services/control-plane/featureflags/store.py: the new kill value is built before the anchor write; only plain assignments and the append follow it.
- services/control-plane/featureflags/admin.py: `propose` withdraws the proposal on any `BaseException` from the record write, then re-raises.
- services/control-plane/tests/featureflags/test_flags_kill.py: a kill value that cannot be built leaves the anchor unmoved; an interrupt withdraws the proposal.
- docs/security/money-kill-release.md: an engage is refused with FLG-050 while the anchor cannot be written.

## Decisions
- None. Left for the founders: N1 (accept that an engage cannot land during an anchor outage, or give engage a path that does not wait on the anchor); Medium 3 remainder (reconcile procedure and owner, or an atomic anchor); Low a and Low b (accept the documented limits or add a persistent key and target-bound epoch).

## Verification
- `pytest services/control-plane/tests/featureflags`: 177 passed (175 before, two new).

## Tokens or cost
Unknown.

## Next step
Different-model security review (Tier 3); founders decide N1 and the limits.
