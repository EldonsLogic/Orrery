# Session log: sec-026-last-lows-1228

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: SEC-026

## Summary
One round on PR #1020 that closes the Lows of the two reads of `8c62c9cfa` (security and code, both PASS), and joins main three times without a clash (`d30b2bfa0`, `992e778d3`, `89412d47f`).

## Files touched
- services/control-plane/identity/support.py: a customer's decision on a visit is logged in their own company (`_log_of`); the checks of an approval moved into `_approvable` and run again after the ticket.
- services/control-plane/identity/repository.py: `transition_grant`, `set_tenant_fields` and `_cas_tenant` take the person who acts and ask inside the write whether they are still signed in; `bump_staff_session` takes one for another account's sessions; requests from before a suspension do not count to the cap of five.
- services/control-plane/identity/service.py, revocation.py: hand that person in; the second-factor switch asks for the role again after the ticket.
- services/control-plane/identity/errors.py: the text of IDN-042, English and Arabic, is also true for a request that still waits.
- Tests: new test_sec026_actor_in_write.py; more in test_sec026_log_place.py, test_sec026_caller_checks.py and test_sec026_tenant_suspension.py; test_hardening.py and test_sec026_tenant_row.py follow the new arguments.
- docs/decisions/ADR-0118 (Proposed), "As built": the same rules.

## Whose log: what changed in the table of the round before
`SupportGrantService.approve` and `revoke`: a customer's own company, from the sealed sign-in; was the company of the stored grant, so an owner of one company who named a visit to another left their person id there. A try by our staff, and one with claims that identity did not make (without a name), stay in the log of the visit's company.

## Decisions
- No new store method and no contract file. Memberships, tenants and grants are in one store, so the question fits into the existing steps as an argument. It is required for grants and the tenant switch, so a call that forgets it fails at once.
- A switch of the second factor that meets a suspension in the same moment is refused now (nobody in a suspended company is signed in). One existing test expected it to go through and says the new thing; a new test keeps its other point, that a concurrent change of another field is kept.
- An invite whose sender has left is not refused here: ADR-0159 item 4 (Proposed) says it still works, so the founders decide. The PR text makes it a condition before the first real invite.

## Security review of the own diff
Looked at: who can reach each write without a person named (nobody: required argument, and `None` is refused), the lock around question and write, staff claims handed in as a customer (no person row, refused), the order of refusals (a refusal before the ticket still costs no code), what the new log place can carry (the visit id of the call, only in the caller's own log). No finding. Left as it is: the store asks whether the person is signed in to the company of the row, while the service has already checked that the sign-in itself is for that company; and ending a visit does not ask for the role again after the ticket, because it only takes access away.

## Tests
- Red before the code: 47. On a copy, 20 changes that each take one fix out or weaken it: every one turns a test red.
- services/control-plane/tests: 3600 passed. services/operate/tests and memory/tests: 7082 passed, 3 skipped. services/studio/tests: 5070 passed. All three with main at `d30b2bfa0`; the two later joins bring web screens, the email connector and its contract, and docs, and leave `services/` as tested. Run again after them: the identity tests, and the test files of these suites that look into `contracts/` with a pattern or name an email folder (packupgrade, test_compiled_v03.py, test_product_samples.py). All pass.
- Docs, hygiene and plan-independence checks: OK.

## Tokens or cost
Unknown.

## Next step
SEC-026: two reviews of PR #1020 at the new head, each with a model other than the author's (ADR-0164), then both founders' decision and their answers to the questions in the PR text. One clause in services/control-plane/README.md (the `audit.py` line) still names the stored grant as the source of the company for approving and ending a visit. #1046 takes over the arguments that the PR text lists.
