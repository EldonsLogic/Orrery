# Session log: sec-026-mfa-review-stepup

Date: 2026-12-18
Author: eldon
Tool and model: claude-code (Opus 5.5), advisor Opus
Plan IDs: SEC-026

## Summary
"MFA for all" and review-queue decisions now spend a single-use step-up ticket bound to the session, the action, the target and a digest of the payload (ADR-0047 F2), the pattern support-grant approve and revoke already use. A fresh MFA sign-in alone no longer changes either. Tests were written first and seen failing.

## Files touched
- services/control-plane/identity/service.py: `MFA_FOR_ALL_ACTION`, `tenant_mfa_digest`, `step_up_redeemer` (None fails closed, IDN-064); `set_tenant_mfa_for_all` spends a ticket bound to the tenant and the new setting, after the type and owner checks.
- services/control-plane/reviewqueue/queue.py: `DECIDE_ACTION`, `decision_digest` (tenant, item, revision, content digest, decision, checklist, note); `ReviewQueue(step_up=...)`; `decide` spends a ticket after every other check (RQ-003 on any failure); the volatile `(subject, auth_time)` set is gone.
- services/control-plane/tests/identity/test_sec026_stepup_mfa_for_all.py, tests/reviewqueue/test_rq_sec026_stepup.py: new tests (missing, reused, other target, other action, other session, flipped setting or decision, redeemer missing, raising or not None, fixed digest vectors).
- tests/identity/conftest.py, test_mfa.py, test_review_fixes.py, test_sec026_tenant_row.py; tests/reviewqueue/rq_support.py, test_queue.py, test_rq_pr219_fixes.py: fixtures wire a real MfaService; old step-up tests now expect the ticket.

## Decisions
- Ticket replaces the time window on both actions (as support approve and revoke did). Review `claim` and `clear_hold` stay on the fresh-sign-in window; not moved in this slice.
- No production composition root wires IdentityService, MfaService or ReviewQueue yet; unwired means refused.

## Tokens or cost
Unknown.

## Next step
SEC-026 stays doing: Tier 3 line-by-line review of this PR; consider moving review `clear_hold` onto a ticket; real store and KMS box wait on Q-222.
