# Session log: sec-026-store-hardening

Date: 2026-12-17
Author: eldon
Tool and model: claude-code (Opus 5.5, worker subagent)
Plan IDs: SEC-026

## Summary
Checked what SEC-026 had already merged (#582 N1/N3/N4/F5, #651 N2/N5/F2/F4, #673 N2 tenant rows, #734 F2 for support-grant approval), then built the next unmet slice: support-grant revoke now spends a single-use step-up ticket bound to `support.revoke`, the grant id and the stored grant's digest (ADR-0047 section 4 names approve and revoke). The 300 s time window alone no longer revokes. Tier 3 (auth), proposed.

## Files touched
- services/control-plane/identity/support.py: `REVOKE_ACTION`; shared `_spend` for approve and revoke; revoke takes `step_up_ticket`, spent after the role checks, fail closed (IDN-064) without a redeemer.
- services/control-plane/tests/identity/test_sec026_stepup_revoke.py: 15 new tests (written first, failed on import).
- services/control-plane/tests/identity/test_hardening.py, test_support.py, tests/blueprintmigration/conftest.py, test_migration_grants.py: existing revoke calls pass a revoke ticket; the Q-155 refreshed-session test now expects IDN-065.
- services/control-plane/README.md, docs/decisions/ADR-0047-mfa-design.md (Proposed): F2 wiring status.

## Decisions
- None new; follows ADR-0047 section 4 and the #734 pattern (digest over the stored grant, one action per ticket).

## Tokens or cost
Unknown.

## Next step
SEC-026: F2 for owner "MFA for all", the review queue, feature flags and ADR-0118 paths; attempt-row expiry, KMS-backed SecretBox and the real store (Q-222).

## Review follow-up (Sonnet review Lows)
Added three revoke tests (real single-use replay, refusal audit denial, concurrent double revoke) and tidied the support.py docstring; mutations (non-consuming take, dropped denial record) failed the first two tests; the concurrent test passes under the first mutation because the status compare-and-set also admits one revoke, so it guards the outcome, not the take.
