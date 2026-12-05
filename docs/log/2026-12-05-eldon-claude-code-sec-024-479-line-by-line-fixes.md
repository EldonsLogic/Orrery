# Session log: sec-024-479-line-by-line-fixes

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-024

## Summary
Wrote the changes from Eldon's line-by-line review of #479 (items 5, 6, 7, 17, 23, 24, 27, 30) into ADR-0087, the security review and the round-1 log. ADR-0087 stays Proposed.

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md: a refused `record_apply` sets `unreconciled` and only the two-founder reconciliation lifts it (item 5); signup and enrolment assertions carry type, tenant, region, audience and expiry, and the writer computes `subject_hmac` itself (item 6); callers named for `precheck_apply`, `register_roles`, `record_apply`, `deprovision_tenant` (with pinned-key evidence) and `bump_epoch`, and the two methods that set `unreconciled` (item 7); ciphertext bound to its row and a per-member signed row set verified on every read (item 17); the fake store's test-only key and host refusal (item 23); PLAN.md wording (item 24); matching tests in section 10.
- docs/security/regional-role-assignment-store-security-review.md: verdict says a different-model re-read of the later text is still owed (item 27).
- docs/log/2026-12-04-eldon-claude-code-sec-024-479-round1-fixes.md: Summary and Files touched filled (item 30; that log is not on main).

## Advisor follow-ups
- Every fence goes through `bump_epoch` (new epoch per episode, so old founder evidence cannot lift a later fence; the section 6 engine-removal fence is now defined); the per-member signed set covers the `member_binding` row; `deprovision_tenant` checks the requester is a human Owner in the effective set.

## Decisions
- None new; the review's recommended options are applied.

## Tokens or cost
Unknown.

## Next step
Different-model re-read of the text added since the first security review, then Accept of ADR-0087 (SEC-024); partner row updates per Q-766.
