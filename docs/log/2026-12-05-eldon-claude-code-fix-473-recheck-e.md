# Session log: fix-473-recheck-e

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / sonnet-5-5
Plan IDs: PLT-034

## Summary
Eldon's re-check of #473: approver linked to requester or a party refused (18/19/21), put_staff guards linked_staff_ids and active and founder on inactive refused (6), both-kinds verify internal and support uses the human-only verify (16).

## Files touched
- docs/decisions/ADR-0085-token-kind-and-session-id-claims.md
- services/control-plane/identity/repository.py
- services/control-plane/identity/service.py
- services/control-plane/identity/support.py
- services/control-plane/tests/featureflags/conftest.py
- services/control-plane/tests/featureflags/test_flags_admin.py
- services/control-plane/tests/identity/conftest.py
- services/control-plane/tests/identity/test_mfa_review_fixes.py
- services/control-plane/tests/identity/test_mfa_service.py
- services/control-plane/tests/identity/test_plt034.py
- services/control-plane/tests/identity/test_review_fixes.py
- services/control-plane/tests/identity/test_sessions.py
- services/control-plane/tests/identity/test_tokens.py
- services/control-plane/tests/reviewqueue/rq_support.py
- services/control-plane/tests/reviewqueue/test_queue.py

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
What the next session should pick up, with plan IDs.
