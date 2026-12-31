# Session log: sec-026-admin-rule-1231

Date: 2026-12-31
Author: eldon
Tool and model: claude-code (Claude Opus 5.6)
Plan IDs: SEC-026

## Summary
When a role with admin rights is given or taken, one of the two people is an owner of the whole company (Q-975, fourth question, answered by both founders on 2026-12-31). Identity checks its half, the rule for both people is code with tests for the role store, and the founders' answers are recorded.

## Files touched
- `services/control-plane/identity/policy.py`: `has_admin_rights` and `check_role_change_people`, the rule for the two people, named on the port `RoleResolver`.
- `services/control-plane/identity/revocation.py`: both role checks refuse if no owner who can sign in could take part (IDN-091).
- `services/control-plane/identity/errors.py`: IDN-091 and IDN-092, in English and Arabic; `services/control-plane/README.md`.
- `services/control-plane/tests/identity/test_sec026_admin_rule.py` (new); `test_sec026_no_role_store_yet.py`: a role store has to be listed there, and its write runs the cases of the rule.
- `docs/decisions/ADR-0194`: point 9, what it amends in ADR-0087 section 3 step 1, the answers. `ADR-0118`: the answers. `INDEX.md`: both, and ADR-0141 is Accepted, as its file says. `docs/open-questions.md`: Q-975. `docs/security/action-policy-table.md`: row AP-PERM-01 and its note.

## Decisions
- ADR-0194 point 9 (Proposed). The partner's yes to ADR-0118 and ADR-0194 as whole records is noted; Eldon's is pending, so both stay Proposed.
- Taken by the writer, listed in ADR-0194 for the founders to change: nobody starts while no owner can sign in; an owner role counts as admin rights, and so does a role for a part of the company; both people can still sign in when the role is written.

## Found on the way
- The table `tenant_blueprint_roles` of ADR-0087 has no column that says whether a role has admin rights or is an owner role. The role store needs both facts for this rule (SEC-024, the partner's lane).
- The executable copy of row AP-PERM-01 (`action_policy_enforcer.py`, the partner's lane) lets two people with `tenant_admin` through. It is not changed here.

## Checks
- Tests first: red without the function, then green. All `test_sec026_*` files of identity, `test_mfa.py` and `test_review_fixes.py`: 1044 passed on the Mac. 19 conditions of the rule were removed or weakened once and a test failed each time. The review found one more that had no test, that an owner role counts as admin rights; it has one now.
- Own security review of the diff: the rule only adds refusals, reads nothing from the caller, and an answer that cannot be read refuses.

## Round 2, after the review at acf07c792 (R131, Claude Sonnet 5.6)
- Eldon answered the open half by button on 2026-12-31: taking admin rights away needs the same two people. The records name giving and taking apart, each with its own words, and quote what the partner typed.
- ADR-0194: the later Blueprint version is listed as the writer's own choice, with a question for both founders (Q-975, fifth); the way out when no owner can sign in; four amendments; how the store asks whether both can sign in.
- The guard in CI runs the cases through the write of each listed store, so a call in dead code does not pass. IDN-091 names the authenticator app.
- `main` was not joined in this round, as asked.

## Round 3, after the review at 0f8a3c446 (approved, one Medium in the test)
- The store cases read the stored rows back through a second handle, after a refusal (nothing left) and after a change (it is there), and ask that code of the listed file ran. Five cases more. A small store in a file shows it: right once, and wrong in seven ways that all turn red, a write before the check among them. A faked write turns red too.
- Q-975, fifth question, covers a role that loses admin rights too and names the price. ADR-0194 says what the test cannot see.

## Tokens or cost
Unknown.

## Next step
SEC-026: the points that are left are in the text of the pull request. Another model reads this change (auth, Tier 3).
