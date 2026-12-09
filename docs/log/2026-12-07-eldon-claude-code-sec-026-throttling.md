# Session log: sec-026-throttling

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / sonnet-5.5 (advisor: Opus, read-only)
Plan IDs: SEC-026

## Summary
SEC-026 slice 1 (throttling): ADR-0047 N1, N3, N4, F5 and Q-251(d) closed in `services/control-plane/identity/mfa/` with tests; the row stays `doing` for the later slices.

## Files touched
- services/control-plane/identity/mfa/service.py: SourceThrottle and gateway `source` required (missing means IDN-060, no counter, Q-224); per-account password back-off for unproven sources, skipped by a source with a recent successful sign-in (N1); account lock answers IDN-060 for right and wrong password with the same store write (padding key) (N3); enrolment password re-entry counted per (subject, source) until it verifies (N4); account lockouts double up to `max_lockout` (F5); config validated so retention outlives any live lock.
- services/control-plane/identity/mfa/store.py: `begin_attempt` gains `max_lockout` and `retention` (strikes, idle expiry); new `begin_backoff`, `remember_source`, `source_proven`, `expire_attempts`.
- services/control-plane/identity/mfa/ports.py: SourceThrottle docstring (required, gateway-supplied source).
- services/control-plane/tests/identity/test_mfa_throttling.py: 16 new tests; mfa_helpers.py, test_mfa_service.py, test_mfa_review_fixes.py pass a source (mechanical).

## Task trail
- Advisor (Opus, read-only) before the approach: cut confirmed; found shared back-off could still lock the owner out (fixed with proven sources), source-key escalation risk (escalate account key only), unequal store writes on the locked path (padding write), retention vs live locks (config check). All applied.
- Advisor (Opus, read-only) before done: no High or Medium; four Lows fixed: a refused attempt still writes the row (equal writes on the locked path, test now compares row state), release also undoes the back-off delay, proven-source rows expire, test for an outage past the free guesses. Both new tests fail without the fixes.

## Decisions
- Back-off refusal answers IDN-061 before the password is checked (reveals nothing about the password; same for unknown subjects, tested). Defaults are placeholders per ADR-0047 section 6: 50 free guesses per account, back-off 1 s doubling to 60 s, proven source 30 days, account lockout cap 24 h, retention 48 h.

## Tokens or cost
Unknown.

## Next step
SEC-026 later slices: N2 and N5 (session_version compare-and-set, one-transaction factor write), F4 lockout and factor-change notices (Q-223), F2 single-use action-bound step-up (Q-443, Q-455, Q-483, Q-544), KMS SecretBox adapter and real compare-and-set store (Q-222), ADRs for revoke and suspend authority (Q-149) and staff roles (Q-225). service.py is now 566 lines; split throttling into its own module in the next slice.
