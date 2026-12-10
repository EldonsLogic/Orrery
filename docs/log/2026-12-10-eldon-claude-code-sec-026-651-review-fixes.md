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

## Delta review (comment 7567621896, at ab569cc6)
- Item 1 (Medium): sign-in reads the marks again after the mint. If one is open, it ends the sessions and answers IDN-064, so the pair is never handed out. Tests cover the customer and staff realms.
- Item 2: a sign-in refused only because of a mark releases its counted attempts. Test: eight refusals, then a sign-in succeeds.
- Item 3: a test where the bump lands after the repository's own read exercises the retry branch.
- Item 4: the `remove_membership` docstring now says IDN-075 means "not removed, retry".
- Item 5: the staff case was added with item 1.
- ADR-0047 N5 wording now matches the code.
- `pytest services/control-plane/tests -q`: 1059 passed. Of the 4 new tests, 3 failed before the fix (the retry test only adds coverage).
- Still a follow-up: the interleaving test for two concurrent removes.

## Partner review (APPROVE with M1 and L1 to L6, at 988fed40; worked from 57201778 after the merge of main)
- M1:
  - After the mint, sign-in checks again that no mark is open and that the active factor set is the one it was checked against. Otherwise it ends sessions and answers IDN-064.
  - New test: a removal that runs start to finish between the check and the mint.
  - ADR-0047 wording corrected. It now states a condition for exposing any sign-in route: one transaction, or a monotonic change counter.
- L1: the mark read after the mint checks the answer's shape; a malformed answer denies.
- L2: a mark dated ahead of the clock is cleared after the repair.
- L3: listed as a cost in ADR-0047.
- L4: `check_role_grant` answers IDN-009 when the membership is gone before the bump.
- L5: a repair that clears a stale mark sends `mfa.factor_changed`.
- L6:
  - F4 is no longer listed as open.
  - Eldon's answers are marked as his alone, and the founder decisions stay open questions.
  - README code range now goes to IDN-076.
  - PR body size corrected.
- `pytest services/control-plane/tests -q`: 1082 passed. The 5 new tests all failed before the fix.

## Line-by-line delta at 0aa42a4f (comment 7570788857)
- Item 1: a change mark is now cleared only when it is at least `change_lease` behind or at least `change_lease` ahead of this clock. One a little ahead is kept. ADR-0047 adds the real-store condition: one clock, or skew well under the lease.
- Item 2: `_minted_in_time` catches every error, so the minted session is ended and the answer is IDN-064.
- Item 3: the repair notice is queued before the marks are removed.
- Info 4: `mfa.factor_changed` is now in the ADR-0047 F4 list, and the repeat notice is accepted there.
- Info 5: the M1 test now asserts that the minted access token is dead (IDN-009) and so is its refresh token (IDN-020).
- Info 6: the ADR-0111 and ADR-0118 index rows are swapped.
- The README Blockers line now carries the M1 condition.
- `pytest services/control-plane/tests -q`: 1085 passed. The 3 new tests failed before the fix.
