# Session log: fix-508-replay-allowance

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: PLT-039

## Summary
Fixed the two PARTLY findings in the partner's fix-check of #508 at a2c88f38: a replay now returns the first decision built from the allowance stored with the request, and the record-denial audit volume rule is specified.

## Files touched
- services/control-plane/metering/store.py: `apply` stores the allowance in force (snapshot) with the request record in the same atomic write and returns it on replay.
- services/control-plane/metering/service.py: replays are decided from the stored allowance; narrower contract stated (plan or meter removed returns the current denial); audit-volume rules: every attempt stored, record policy denials collapsed per minute, attempts capped at 300 per tenant and subject per minute (refuse before counting), caller back-off.
- services/control-plane/README.md: metering paragraph matches the replay and audit-volume rules.
- services/control-plane/metering/model.py: `Decision.replayed` comment.
- services/control-plane/tests/metering/test_metering.py: the partner's repro (cap 100 to 200, remaining stays 40), mode and warn_bp changes, replay after the meter is removed. 71 tests pass.

## Decisions
- Second commit after an advisor check: the first wording collapsed attempts, which the port cannot decide when the attempt arrives; replaced by store-every-attempt plus a cap.
- The 300/minute attempt cap is a number chosen in this session; the founders may change it.
- The record-denial volume bound is a doc-only rule for the real audit port (same as the check-denial precedent); the fake still stores everything.

## Tokens or cost
Unknown.

## Next step
Partner fix-check of the new head. PLT-039 stays blocked until Q-775 is answered by both founders.
