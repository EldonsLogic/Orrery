# Session log: sec-026-join-tests-1228

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: SEC-026

## Summary
Main (6869b6d00) is joined into PR #1020, main's tests use the new calls of SEC-026, and a role for one part of the company no longer acts on members of the whole company.

## Files touched
- services/control-plane/tests/packpublish/test_desk.py, test_desk_failures.py: the person ends their own sessions with their own live sign-in, which needs no ticket.
- services/operate/tests/agui/test_updates_checks.py, test_updates_rights.py: two suspensions are set up by the store's own write, as in the other suites of SEC-026.
- services/control-plane/identity/policy.py: `is_company_owner`, next to main's `is_company_owner_or_admin` (ADR-0159).
- services/control-plane/identity/revocation.py: `_may_act_on` asks for a role for the whole company, for the caller and for the owner who stays. A member with a role of no stated scope is refused (IDN-012, reason `role_scope_missing`).
- services/control-plane/identity/service.py: `set_tenant_mfa_for_all` takes an owner of the whole company, because it ends every session. An `import json` without a use is gone.
- services/control-plane/identity/errors.py: IDN-080 says "the whole company", in English and Arabic.
- services/control-plane/tests/identity/conftest.py: the sample roles state their scope. New: test_sec026_role_scope.py.
- docs/decisions/ADR-0118 (Proposed): one sentence, a proposal for both founders.

## Why the rule is this strict
`RoleInfo` names the kind of scope and not which branch, so identity cannot tell whether two people belong to the same branch. A role for a part of the company therefore acts on nobody else.

## Tests
- Before the code, 87 of the new tests were red. On a copy, each of the six new guards taken out once: a test turned red every time.
- services/control-plane/tests: 3399 passed. services/operate/tests/agui: 575 passed, 2 skipped.
- Docs, hygiene and plan-independence checks: OK. The merge-bookkeeping check is red on `identity/service.py`, because the join was resolved by hand there.

## Decisions
- None taken here. Open for both founders: does it take a role for the whole company to act on another member (ADR-0118)?

## Still open
- `check_role_grant` ends the member's sessions and trusts its caller.
- Approving or ending a support visit (`identity/support.py`) still counts an admin of one branch.
- services/control-plane/README.md and ADR-0159 item 2 still describe the wider rule for ending a member's access.

## Tokens or cost
Unknown.

## Next step
SEC-026: two reviews of PR #1020 at the new head, each with a model other than the author's (ADR-0164), then both founders' decision.
