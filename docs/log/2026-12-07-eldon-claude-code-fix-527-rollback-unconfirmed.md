# Session log: fix-527-rollback-unconfirmed

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: CMP-059

## Summary
Fixed the one open finding of Sam's fix-check on #527 at `a775255b` (Medium, PARTLY): with the earlier version still allowed, a roll-back could end an unconfirmed forward move (`moving` or `unknown`) as `rolled_back` on the mover's `current` answer, or as `rollback_superseded` on a pin read, while the forward call might still land. Now the pin read guard applies whatever the earlier version's status: only a pin on the target is a fact; anything else holds `rollback_outcome_unknown` and the roll-back call is not made. Also merged #520's branch (with main) into this branch; #520 got `CMP-053: merge main` only (no open finding there).

## Files touched
- services/control-plane/packupgrade/scheduler.py: `_roll_back_step` guard for unconfirmed moves no longer depends on `allowed`; docstring.
- services/control-plane/tests/packupgrade/test_packupgrade_schedule.py: the never-landed unknown move now holds (was the gap Sam's fake showed).
- services/control-plane/tests/packupgrade/test_packupgrade_canary_lbl3.py: allowed earlier version with pin on earlier, third or no version holds; a late landing is rolled back after a release.
- services/control-plane/packupgrade/README.md, docs/decisions/ADR-0093-tenant-upgrade-scheduling.md: wording matches (sections 5 and 6).

## Decisions
- None new: Sam offered "hold pending CMP-047"; this applies the rule ADR-0093 section 6 already had for a withdrawn earlier version to every unconfirmed move. Known liveness limit unchanged (until CMP-047, a forward move that never landed keeps the market held).

## Tokens or cost
Unknown.

## Next step
Sam's fix-check of #527; partner APPROVE on #520 once #527's amendment is in (ADR-0093 lands with both).

## Advisor (Opus, read-only)
Verdict OK, no blocker. One Low residual written into ADR-0093 section 6: an outside move to exactly the target while this schedule's forward request is undelivered lets a late `check_upgrade` land after the roll-back; CMP-047 must make `check_upgrade` compare-and-set on `fromVersion`.
