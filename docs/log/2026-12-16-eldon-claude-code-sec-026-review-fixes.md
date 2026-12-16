# Session log: sec-026-review-fixes

Date: 2026-12-16
Author: eldon
Tool and model: claude-code, Claude Opus 5.5 (worker under the coordinator); advisor Opus 5.5
Plan IDs: SEC-026

## Summary
This session fixes the partner's round-1 review of PR #734 at 8f13a890 (review 6374943423, APPROVE with 2 Medium and 6 Low). It covers M1, M2 and L1 to L5, and records L6 here.

## Files touched
- `services/control-plane/identity/support.py`:
  - M1: the reason is stripped first. It is then refused (IDN-043) only for a control character (Cc), a lone surrogate (Cs) or a bidi override, embedding or isolate character (U+202A to U+202E, U+2066 to U+2069). The old `isprintable()` check refused U+200F, U+200C, non-breaking spaces and a trailing newline, all of which ordinary Arabic typing produces. The length limit now applies to the stripped text.
  - L3: the docstring of `support_grant_digest` states the exact encoding.
  - L4: a redeemer result other than `None` is refused with IDN-064.
  - L5: a scope item must be a plain permission id (`[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}`, checked with `fullmatch`).
- `services/control-plane/tests/identity/test_sec026_stepup_approvals.py`:
  - An Arabic reason containing U+200F, U+200C, a non-breaking space and a trailing newline is accepted, stored stripped and approved end to end.
  - Refusal cases for every bidi control and for DEL.
  - The length limit is checked after the strip.
  - Scope-item cases.
  - A fixed digest vector with Arabic text, its hex computed outside Python from hand-written bytes.
  - L4: a redeemer that returns a value.
  - L1: the empty-session guards in `step_up_for` and `redeem_step_up` are now reached through a stand-in object, and the test checks that the ticket store is never touched.
  - L2: the grant and redeem audit events must both carry `support.approve <grant id>`. That string fits the 200-character audit cap.
- `services/control-plane/README.md`, M2:
  - Approval spends a single-use ticket bound to the grant.
  - `support.revoke` and "MFA for all" keep the 300 s window.
  - The Q-155 open item now says only support-grant approval is wired.

## Records (L6)
- ADR-0047 (MFA design) is **Proposed**, not accepted. The earlier log's phrase "as accepted" is wrong; this note corrects it, and that log is not edited.
- The earlier log does not mention Eldon's line-by-line finding or its fix commit 8f13a890 (lone-surrogate reason refused at request). This session's fixes come after that commit.
- ADR-0047 line 38 still lists support grants as "not yet wired". That file is outside this fix's allowed paths, so it is left open for the coordinator.

## Checks
- Mutation checks, one at a time:
  - removing the `step_up_for` session guard: a test fails;
  - removing the `redeem_step_up` session guard: a test fails;
  - reverting the audit detail to the action only: a test fails.
- The new M1, L4 and L5 tests failed on 8f13a890 before the fix.
- `tests/identity`: 544 passed (16 in the SEC-026 file before the new tests).
- Full `services/control-plane`: 1389 passed, 3 skipped.

## Security review of this diff (in-session, same model as the author; it does not satisfy RULES 42)
- Fails closed throughout:
  - a non-string reason is IDN-043;
  - a reason that is empty after the strip is IDN-043;
  - the bidi ranges are exact: `range(0x202A, 0x202F)` and `range(0x2066, 0x206A)`;
  - the scope pattern uses ASCII classes and `fullmatch`, so a trailing `\n` cannot pass;
  - the redeemer result check runs after the ticket is spent, so the ticket is burned and the grant stays pending.
- Residuals, not fixed:
  - Other format characters are still allowed in a reason: U+200B, U+2060, U+FEFF, U+061C, the deprecated U+206A to U+206F, line and paragraph separators U+2028 and U+2029, and private-use characters. The review asked to keep the refusal list narrow.
  - The strip now runs before the length check. That is linear work on an oversized input; the gateway must bound the body size.
  - IDN-043's public text is still generic. It lives in `errors.py`, outside scope.

## Decisions
- None. Every fix follows the partner's review findings.

## Tokens or cost
Unknown.

## Next step
- SEC-026, PR #734, before merge:
  - Eldon confirms line by line at the new head.
  - A RULES 42 security review by a different model or founder, naming the new head.
  - ADR-0047 line 38 updated ("support grants wired").
