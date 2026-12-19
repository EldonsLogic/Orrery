# Session log: sec-026-review-queue-race

Date: 2026-12-19
Author: eldon
Tool and model: claude-code (Claude Opus 5.5, worker subagent of the coordinator)
Plan IDs: SEC-026

## Summary
Review-queue appends now name the head seq they folded, so a hold, resubmission or second decision landing between fold and append is refused (RQ-005 `moved`) and the log stays valid (#832 L4, Q-483); `redeem_step_up` refuses any ticket that is not 64 lowercase hex before the store is asked; `clear_hold` spends a single-use ticket bound to `review.clear_hold` and the item as shown instead of the 300 s window (#832 L3).

## Files touched
- services/control-plane/reviewqueue/queue.py: `_append(..., expect_seq)`, `CLEAR_HOLD_ACTION`, `clear_hold_digest`, `clear_hold(step_up_ticket=)`, `_spend` takes the action.
- services/control-plane/identity/mfa/stepup.py, service.py: `ticket_ok` shape check in `redeem_step_up`.
- services/control-plane/tests/reviewqueue/test_rq_sec026_race.py, tests/identity/test_sec026_ticket_shape.py: new tests (written first, seen failing).
- services/control-plane/tests/reviewqueue/rq_support.py, test_queue.py, test_rq_pr219_fixes.py, test_rq_pr219_round2.py: helper mints a clear_hold ticket; forged appends pass `expect_seq`.

## Decisions
- `clear_hold_digest` binds tenant, item, revision, content digest and head seq, so any event after the view voids the ticket.
- A ticket is spent before the append: a refused append leaves it spent (the reviewer mints a new one).

## Tokens or cost
Unknown.

## Next step
- SEC-026: the real store's atomic write with the `expect_seq` compare-and-set stays open (Q-441, Q-483).
- Docs outside this slice's paths still say `clear_hold` uses the time window: `services/control-plane/README.md` (line 22, 25) and ADR-0047 F2 "as built" (supersede or add a note in a later slice). `claim` still uses the 300 s window.

## Review round 1 (#845, approved, no High or Medium)
- `hold_item` re-folds and retries a `moved` append up to `HOLD_ATTEMPTS` (3), then returns `moved` for the caller to retry; tests for retry, racing hold, give-up.
- Ticket-reuse tests now check the grant is gone from the store and retry with the same binding, so they fail if tickets are never consumed (checked by making the store non-consuming).
- Interleaving tests for the resubmit, claim, release and clear_hold `expect_seq` sites.
- `services/control-plane/README.md`: `clear_hold` ticket, `expect_seq`, hold retry. `rq_support.clear_hold` catches only KeyError, ReviewError, IdentityError.
- Tests: reviewqueue and identity 837 passed.
- Round 2: `hold_item` reads the host clock on each attempt, so a racing event stamped later no longer turns the retry into RQ-002; test added (failed first). 838 passed.
- Round 3: `hold_item` folds first, then reads the clock, in each attempt; test for an event stamped later between the two (failed first). 839 passed.
