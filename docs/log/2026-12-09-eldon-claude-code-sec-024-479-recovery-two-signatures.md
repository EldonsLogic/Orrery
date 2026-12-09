# Session log: sec-024-479-recovery-two-signatures

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: SEC-024

## Summary
Fixed the blocking findings of an independent read of ADR-0087 rule 3 (owner recovery). The requesting founder now signs the rule 4 tuple with their own pinned key, so every recovery carries two distinct pinned founder signatures. This changes text the partner decided on 2026-12-06, so it needs the partner's agreement and a fix-check. Docs only; nothing tested beyond the repo checks.

## Files touched
- docs/decisions/ADR-0087-regional-role-assignment-store-design.md: rule 3 (requester signature, requester named in the recovery record, one-approver branch only while exactly two founder keys are pinned, precise statement of ADR-0038 item 13), rule 4 (requester evidence, single use per signature), rule 5 (delay not shorter than the 24-hour review window, requester alerted at once, fail closed on an overdue or rejected review), residual risk wording, five "two-person" places, section 10 refusal tests, staff-reference key version id, security event for verified-staff refusals, non-standing decrypt note, section 8 lookup paragraph not accepted, retention end as an open point.
- docs/security/regional-role-assignment-store-security-review.md: author addition after the freeze, not reviewed.
- docs/open-questions.md: Q-737 notes the amendment; Q-737 and Q-836 are not decided here.

## Decisions
- None. Q-737 (amendment) and Q-836 stay with the founders.

## Tokens or cost
Unknown.

## Next step
Partner's fix-check of this commit; a different-model security re-read of the amended rules 3 to 5 (SEC-024).
