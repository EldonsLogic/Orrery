# Session log: sec-026-support-visit-scope

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: SEC-026

## Summary
Letting our support into a company now takes an owner or admin of the whole company. Ending a visit stays open to an owner or admin of any part of it.

## Files touched
- services/control-plane/identity/support.py: `approve` asks `is_company_owner_or_admin`, the helper that `revocation.py` uses.
- services/control-plane/tests/identity/test_sec026_role_scope.py: the tests of both rules. tests/identity/test_support.py and tests/blueprintmigration/conftest.py: the sample owners and admins state their scope.
- services/control-plane/README.md: who may act on a member, approve a visit, end one, and switch the second factor on for everybody.
- docs/decisions/ADR-0118 (Proposed): the same, and the difference to ADR-0159 item 2.

## Why ending a visit stays open to more people
It is a stop. It sets the status of that one visit to ended, for good, and writes nothing else. It still asks for a single-use code. The price: an admin of one branch can end or turn down a visit that the whole company wanted, and support has to ask again.

## Tests
- Before the code, 16 of the new tests were red. On a copy, five changes to the two role checks and the ticket each turned a test red.
- services/control-plane/tests: 3454 passed. The operate tests that use identity (agui folder, runtime/test_gateway_caller.py): 575 passed, 2 skipped, and 13 passed. The four studio files that use it (test_apphost_decide, test_product_samples, test_apphost_try, test_online_store): 119 passed.
- Docs, hygiene and plan-independence checks: OK.

## Other role checks without a scope in the identity core
- `identity/invites.py` line 31: whoever holds the permission `member.invite` invites into the whole company. The role store gives permissions as bare names without a scope, so this needs a change to its answer first. Open.
- `identity/service.py` `check_role_grant`: no caller to check yet (known, still owed).
- The rules for who needs a second factor count a role of any scope, which is the stricter way. Nothing to change.

## Decisions
- None taken here. Both rules are a proposal for both founders (ADR-0118).

## Tokens or cost
Unknown.

## Next step
SEC-026: two reviews of PR #1020 at the new head, each with a model other than the author's (ADR-0164), then both founders' decision.
