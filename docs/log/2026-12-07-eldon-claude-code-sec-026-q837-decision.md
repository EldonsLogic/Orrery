# Session log: sec-026-q837-decision

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / fable-5.2 (advisor: Opus, read-only)
Plan IDs: SEC-026

## Summary
Decided Q-837 for Eldon and built it in #582: a code lane. A sign-in attempt that the per-account back-off would refuse is still evaluated when it carries a second-factor code, so a paced spray from rotating sources can no longer keep out an owner on a new device or address.

## Files touched
- services/control-plane/identity/mfa/service.py: `_password_gate` returns (keys, code lane); `_account_after_password` counts a verified password on the lane's own key in the lane; `sign_in` answers IDN-061 for every lane failure; `_clear` also clears the lane key; module note updated.
- services/control-plane/tests/identity/test_mfa_throttling.py: the strict xfail is now a passing test; ten abuse-case tests added; one older assertion updated (a fresh source with password and code now gets in during a spray, so that line tests password-only).
- docs/open-questions.md: Q-837 answered.

## Task trail
- Coordinator task fable-q837. Options scored on security, correctness, scalability, ease of use, performance, cost and token use (equal weight): code lane 30 of 35; accept and rely on the gateway limiter 24; gateway device token 22; per-source-class slots 18.
- A first draft let every code-bearing attempt skip the back-off. Dropped before any commit: it removed the cap on password evaluations that count on the account key, so a dictionary containing the password could lock the owner everywhere. The lane's own key fixes that.
- Mutation checks: lane counting on the account key, lane failures answering IDN-060, and no lane each fail three or more of the new tests.
- Advisor (Opus, read-only) on the final diff: no High. Medium, accepted and pinned by a test: the lane does not read the account lock, so a password holder gets both escalating budgets of code guesses (sharing one budget would let a dictionary that contains the password lock the account). Lows: hash work under a code-bearing flood is bounded only by the gateway limiter (recorded in Q-837); `_match` does not pad the factor-secret open, so timing varies with the number of factors (older code, for the partner review). Test name corrected.
- Control-plane tests: 676 passed, 3 skipped.

## Decisions
- Q-837 answered in docs/open-questions.md (no new ADR: it completes ADR-0047 N1 inside SEC-026 and changes no contract).

## Tokens or cost
Unknown.

## Next step
Partner Tier 3 review of #582. The sign-in screen (when built) must ask for the code and resend when a password-only attempt gets IDN-061. The real attempt store needs no new method for the lane (it uses `begin_attempt`).
