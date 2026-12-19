# Session log: web-062-decision-lock

Date: 2026-12-19
Author: eldon
Tool and model: claude / opus-5.5 (delegated worker)
Plan IDs: WEB-062

## Summary
Fixed the partner review's Medium on PR #850: owner decisions on the threaded demo host are now serialised, so two decisions sent at once can no longer both answer 200 while one is lost.

## Files touched
- services/studio/apphost.py: one `_deciding_lock` held around `decision()` and around the decision-mode read in `review()` (lock order is always this lock, then `_lock`)
- services/studio/tests/test_apphost_decide.py: `test_two_decisions_at_once_are_serialised_and_none_is_lost` injects a pause between the store's check and its write on the first commit, sends an approval and a rejection together, and checks that every 200 is in history. It failed 3 of 3 runs before the lock (both 200, history kept only the approval) and passed 5 of 5 after.

- web/app/src/approval/LiveApproval.tsx, messages/en.json, ar.json, live.test.tsx: Reviewer B's Medium. The live review always shows a notice (`ownerApproval.live.examples`) that the covered items and prices are examples, using the wording from b3f915f81 in both languages. The new test, for both languages and with decisions on and off, failed 4 of 4 before the change. After it, all 1504 vitest tests, the 265 script tests, typecheck and lint pass.

## Decisions
- None. The lock covers the whole decision, step-up grant included; the request body is read before the lock, so a slow client cannot hold it.

## Tokens or cost
Unknown.

## Next step
Founder line-by-line review of PR #850 (Tier 3); the partner review's Lows stay open in that PR.
