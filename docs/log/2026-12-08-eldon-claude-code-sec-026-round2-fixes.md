# Session log: sec-026-round2-fixes

Date: 2026-12-08
Author: eldon
Tool and model: claude-code / opus-5.5 (fixes); different-model security review of 0508277b..head before handing to the partner
Plan IDs: SEC-026

## Summary
Fixes in #582 for the partner's round-2 review (at 0508277b): M1 key hygiene, M2 nothing reset by a denied sign-in, M3 missing tests, Lows L1, L2, the `remember_source` audit hook and the ADR-0047 N3 wording.

## Files touched
- services/control-plane/identity/mfa/service.py: `_ok_text` refuses blank, padded and control-character ids; (subject, source) keys length-prefix the subject; `_precheck` runs the token-issue checks (IDN-009/010/011/012/013) for every sign-in before any factor is consumed or counter cleared; config needs `attempt_retention >= backoff_cap + attempt_window`; `source_proven ... is not True`; a failed `remember_source` is audited platform-only.
- services/control-plane/identity/mfa/ports.py: `source` never from X-Forwarded-For or Forwarded; ids are matched exactly (canonical ids only).
- services/control-plane/tests/identity/test_mfa_throttling_review.py: M1, M2, M3 and Low tests; 15 fail on the previous head.
- docs/decisions/ADR-0047-mfa-design.md (Proposed): N3 notes what is built.

## Decisions
- L3 (attempt handle for `release_attempt`, platform-only lockout audit event) left for the real-store slice (Q-222) and F4; listed in the PR comment for both founders.

## Tokens or cost
Unknown.

## Next step
Partner fix-check of #582; L3 with the real attempt store (SEC-026 later slices).
