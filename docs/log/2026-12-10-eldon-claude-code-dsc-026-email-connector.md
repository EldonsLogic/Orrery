# Session log: dsc-026-email-connector

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: DSC-026

## Summary
First slice of the email sending connector: the send gate (tenant separation, sender domain, consent, suppression, sandbox allowlist, payload hash, confirmation and approval, template pin, fail closed) against an in-memory sandbox provider, synthetic data only; 29 tests pass locally.

## Files touched
- docs/PLAN.md: DSC-026 `blocked` to `doing` (DSC-025 done, capability-matrix cell signed "proof pending", ADR-0076 Accepted, per the coordinator's brief). This slice makes no engine writes, so the M1-exit condition does not apply to it.
- connectors/email/README.md: scope, what is enforced, what remains.
- connectors/email/email_connector/gate.py: `execute_send` and the per-recipient checks.
- connectors/email/email_connector/memory_store.py, sandbox_provider.py: test store with outage switch; fake provider that never opens a socket.
- connectors/email/tests/test_send_gate.py: 29 tests.

## Decisions
- Standard library only (no new dependency). Assumptions stated in code: `recipientSetHash` is sha256 of the JCS of the sorted contactRef list; the address is normalised by trim and lowercase before HMAC. Both are not fixed by the contract and need confirming in a later slice.
- Suppression lifts are not honoured until lift validation is built (an active entry always suppresses; advisor finding, fail closed).
- Tracking requests are refused (`EML-010`) until the per-recipient tracking-consent gate exists.

## Blocker (needs a founder or a follow-up in shared paths)
- `.github/workflows/tests.yml` refuses a changed test file outside its suite allowlist and has no `connectors/email/tests` job; that file is outside this task's paths. Needed: add `connectors/email/tests/*` to the allowlist and a step `python3 -m pytest connectors/email/tests -q` (stdlib plus pytest only). Until then the tests CI job fails on this PR.
- The schema's address-hash rehash rule string (SEC-031 review left it to DSC-026) lives in `contracts/`, outside this task's paths: not changed.

## Tokens or cost
Unknown; one session, no subagents.

## Next step
DSC-026 later slices: webhooks (four schemes), dedup, age and stale-revoke, suppression before ack, one-click endpoint, lift validation, key rotation, connect staging, rendering with output filter, tracking consent, rate limits and warm-up, real adapters. Different-model security review of this PR (Tier 3).

## Review fixes (Sonnet security review of #680, same session)
- Pulled the coordinator's CI wiring commit 98f7b17d (tests.yml, shared path, not mine).
- Tests for each finding written first (they failed), then fixed in connectors/email only: M1 field and address checks; M2 contact-only lift of a revoke, revoke wins ties; M3 atomic key and per-recipient claims, at most once per recipient; M4 token hash bound to tenant, connection, send key, contact, purpose. Lows fixed: L1 EML-006, L2 caller must be sentBy and voids only over the claimed hash, L3 voids written back, L4 full secret-ref pattern with connection, L5 per-recipient check before each send, L6 consent country from the contact, L7 no cause or detail text; Info enum values refused.
- Left with reason: L8 audit and events (needs the audit writer, later slice, listed in README); Info allowlist by address and Unicode normalisation (later slice). 62 tests pass.
