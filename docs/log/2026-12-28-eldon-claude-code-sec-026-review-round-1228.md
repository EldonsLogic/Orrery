# Session log: sec-026-review-round-1228

Date: 2026-12-28
Author: eldon
Tool and model: claude-code / Claude Opus 5.6
Plan IDs: SEC-026

## Summary
One repair round on PR #1020 after the two reads of `a70557671`: whose log a refusal goes to, support visits after a suspension, the person who acts inside the write, and the texts.

## Files touched
- services/control-plane/identity/tokens.py: `own_tenant`, the company of claims that identity made.
- services/control-plane/identity/revocation.py, service.py, invites.py, agent_tokens.py, support.py, mfa/service.py: the company of each audit record.
- services/control-plane/identity/repository.py: `_cas_membership_by` (was `_cas_membership_keeping_owner`) also asks `still_signed_in` for the person who acts.
- services/control-plane/identity/models.py, support.py: a support request keeps the company's `suspension_seq`; approval and each use compare it.
- services/control-plane/identity/errors.py: texts for IDN-012, 013, 015, 040 and 042; IDN-081 and 082 say "owner of the whole company".
- Tests: new test_sec026_log_place.py; more in test_sec026_caller_checks.py and test_sec026_tenant_suspension.py; one fake in test_sec026_hardening.py follows the renamed step.
- services/control-plane/README.md, docs/decisions/ADR-0118 (Proposed): the same rules, and Eldon's answer of 2026-12-28.

## Whose log: every act of the identity core that writes a record
| Act | Company of the record | Changed |
|---|---|---|
| `revoke_sessions`, `suspend_membership`, `remove_membership`, `set_tenant_mfa_for_all`, `InviteService.create` | from the sealed sign-in; was the one the call named | yes |
| `end_own_sessions`, `step_up`, `step_up_for`, `redeem_step_up`, `begin_totp_enrolment`, `regenerate_recovery_codes`, `remove_factor` | from the sealed sign-in; claims that identity did not make now name none | yes |
| `MfaService.sign_in` | the one asked for, only when the person has a membership there; before, any typed name landed in it | yes |
| `check_role_grant` | the same; before, any person id | yes |
| `issue_run_token` | the one asked for, only after the caller is known to be the agent runtime; before, any caller's ids | yes |
| `SupportGrantService.check_access` | the one asked for; the visit is named only when it belongs to that company; before, any text | yes |
| `SupportGrantService.request`, `verify_customer_token`, `refresh` | the one asked for, without text and without an unchecked name | no |
| `issue_customer_token` | the one asked for, with the id of the person who signed in, no text | no |
| `record_repeated` | written by our own stream for a token it has verified | no |
| `SupportGrantService.approve`, `revoke`; `InviteService.accept` (the new membership) | from the stored grant or invite | no |
| staff sign-in, staff changes, staff sessions, asking for and approving a suspension, `confirm_totp_enrolment`, `begin_staff_bootstrap`, notices, `accept` itself, channel lookups | none: the platform log | no |

Outside the identity core, seen and not changed: `services/control-plane/reviewqueue/queue.py` `_run` writes a refusal with the company and the item id of the call. A probe with no sign-in put its own text into the log of the company it named.

## Decisions
- A suspension ends every support visit and request of the company for good (ADR-0118, "As built"), a proposal for both founders. Chosen over a clean-up of open visits at the moment of suspension: a number that is compared cannot fail half-way.
- A removal that is refused inside the write leaves the refresh tokens of the other person revoked, as before. Turning the order round would log a refusal for a removal that did happen whenever the second step fails.

## Tests
- Red before the code: 43 of the first 44 tests on the log, 35 on the person who acts, 3 on visits, 6 on the texts. The self check of an approver (`approver_is_requester`) had no test of its own; it has one now.
- On a copy, 29 changes that each take one guard out or weaken it: every one turns a test red.
- services/control-plane/tests: 3551 passed. services/operate/tests: 6908 passed, 3 skipped. services/studio/tests: 5070 passed.
- Docs, hygiene and plan-independence checks: OK.

## Tokens or cost
Unknown.

## Next step
SEC-026: two reviews of PR #1020 at the new head, each with a model other than the author's (ADR-0164), then both founders' decision. #1046 is stacked on this branch and has to take over the new arguments of `bump_membership_session` and the log rule for `check_role_grant` and `check_role_removal`.
