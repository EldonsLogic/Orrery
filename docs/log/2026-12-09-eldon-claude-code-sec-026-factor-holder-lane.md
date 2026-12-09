# Session log: sec-026-factor-holder-lane

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-026

## Summary
Closed the independent review's blocking finding on PR #582 line-by-line item 1 with option (a), Eldon's recorded answer: in the code lane a verified code now counts on the lane key, so someone holding the second factor without the password can no longer guess the password without limit; step-up and enrolment-confirm success clear only the step-up key. `pytest services/control-plane/tests -q`: 880 passed (was 878).

## Files touched
- services/control-plane/identity/mfa/service.py: `_account_after_password` ticks the real key when `password_ok or (lane and code_ok)` and allows only when the password verified; `sign_in` passes `code_ok=match is not None`; `step_up` and `confirm_totp_enrolment` clear only the step-up key on success (before, they also deleted the account and lane keys, lock and strikes); module docstring updated.
- services/control-plane/tests/identity/test_mfa_throttling.py: `test_a_factor_holder_cannot_guess_the_password_through_the_code_lane` (500 wrong passwords with valid codes from fresh sources, then the right password is refused; signed in before the change), `test_step_up_success_clears_only_its_own_key` (failed before the change); the third case of `test_code_lane_gives_one_answer_and_the_same_number_of_store_calls` becomes `["pw", "lane"]` (a wrong password with a valid code counts on the lane key; the store-call count is unchanged).
- docs/decisions/ADR-0047-mfa-design.md (Proposed): N1 "as built" names the factor-holder case, the new tests and the stranger cost.
- docs/open-questions.md: Q-837 answer says a verified code also counts on the lane key, with the reason.

## Decisions
- Q-837 option (a) of the independent review (Eldon's standing rule: the Recommended option is his answer). Rejected: (b) accept the factor-holder gap and only record it.

## Tokens or cost
Unknown.

## Next step
Partner re-review and formal APPROVE (SEC-026).
