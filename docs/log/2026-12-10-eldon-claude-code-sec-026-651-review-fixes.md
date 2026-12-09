# Session log: sec-026-651-review-fixes

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-026

## Summary
These are fixes in #651 for Eldon's line-by-line review at c73a7e7f (comment 7567369733), all in the same PR. Tests were written first. The row stays `doing` and no plan rows were added.

## Files touched
- services/control-plane/identity/mfa/service.py:
  - Item 1 (Medium): sign-in issues no token while any change mark remains after the repair (IDN-064).
  - Item 2: the docstring states the repair-first order.
  - Item 4: the `redeem_step_up` wording.
- services/control-plane/identity/mfa/stepup.py: item 4 wording.
- services/control-plane/identity/service.py:
  - Item 5: `_bump_all` bumps every row and raises IDN-075 at the end. It is used by `end_person_sessions`, `suspend_tenant` and `set_tenant_mfa_for_all`.
  - Item 8: `step_up_available` is a hint only.
  - Open point 4: `remove_membership` uses the new compare-and-set delete.
- services/control-plane/identity/repository.py:
  - Item 6: misuse now answers IDN-051.
  - `remove_membership_recording_version`: raises the high-water mark to the current row's version, then deletes that row only if it is unchanged.
  - `_cas_membership(expected, None)` deletes the row.
- services/control-plane/tests/identity/test_sec026_hardening.py: 9 new tests. 4 failed before the fix (items 1, 5, 6 and the high-water mark). The other 5 cover item 7 (a) to (d).
- docs/decisions/ADR-0047-mfa-design.md (Proposed):
  - The cost list gains items 1, 2, 3 and 9, with the recommended acceptance.
  - The F2 wording now covers item 4 and item 8.
  - The notice-timing answer: out-of-band lock notices are a condition for any sign-in route.
- docs/decisions/ADR-0118 (Proposed): the recommended answers for open point 3.

## Task trail
- `pytest services/control-plane/tests -q`: 1055 passed, 3 skipped (was 1046).

## Decisions
- These are the recommended answers from the review, recorded in ADR-0047 and ADR-0118, which are still Proposed.

## Tokens or cost
Unknown.

## Next step
- Partner review and a different-model review of #651.
- Not done: the extra interleaving test for the two concurrent removes (both requests pass the session check, then interleave). It is listed in the PR comment.
