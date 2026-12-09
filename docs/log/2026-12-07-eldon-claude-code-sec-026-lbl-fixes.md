# Session log: sec-026-lbl-fixes

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5 (independent read-only review of the Risky items: a different, stronger model)
Plan IDs: SEC-026

## Summary
Fixes from Eldon's line-by-line review of #582 (SEC-026 slice 1), made in #582 itself: session-only code guesses no longer lock sign-in, paced code guesses now reach the escalating account lock (F5), and a source is proven only after a completed sign-in.

## Files touched
- services/control-plane/identity/mfa/service.py: `step_up` and `confirm_totp_enrolment` count on their own escalating `stepup:` key that sign-in never reads (item 8: a stolen session could hold the owner's sign-in locked for up to 24 h); the key is cleared by any success. `remember_source` runs after tokens are issued, best effort (item 12). Docstring notes the N3 ordering and the Q-837 residual.
- services/control-plane/identity/mfa/store.py: an escalating key also locks after 2 x max_attempts attempts since its last lock, however they are paced over windows (item 16; before, 5 per window never locked, about 480 code guesses a day); `release_attempt` undoes that count too.
- services/control-plane/tests/identity/test_mfa_throttling.py: four tests; three fail on the previous head.
- docs/open-questions.md: Q-837, back-off residual for owners on unproven sources (new defect found in review; needs a design decision before any sign-in route).

## Decisions
- N3 (ADR-0047) is met by checking the account lock after the password with equal store work, not before as its text words it; same answer, no timing signal. Recorded in the module docstring; no ADR change.

## Tokens or cost
Unknown.

## Next step
Partner Tier 3 review of #582; Q-837 decided before any sign-in route (SEC-026 later slices).
