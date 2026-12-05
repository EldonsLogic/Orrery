# Session log: plt-034-partner-round-3

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: PLT-034, PLT-047

## Summary
Addressed the partner's round-3 review of PR #473 (CHANGES at `0bc6f562`). Eleven tests in `test_plt034_round3.py` were written first and all failed on the real defect before the fix; services/control-plane 557 pass.

## Files touched
- services/control-plane/identity/repository.py: every staff write is a compare-and-set (`_cas_staff`, `_cas_staff_pair`); a session version never goes down; field-only `bump_staff_session`, `set_staff_founder`, `change_staff_link` with retry (High 2).
- services/control-plane/identity/service.py: revocation and apply use the field-only writes (High 2); the token kind is checked inside one verify decision (Medium 1); roles of a missing staff record fail closed (Medium 2); an approved change is audited with action, parties, requester, approver and founder transition before it applies, and stays pending if the audit fails (Medium 3).
- services/control-plane/identity/mfa/service.py: a staff factor change uses field-only `set_staff_mfa` (advisor finding: the last whole-row staff write; one line, outside the PR's earlier file list).
- services/control-plane/tests/identity/test_plt034_round3.py: new; test_plt034.py: three apply-failure hooks moved to `change_staff_link`.
- docs/PLAN.md: PLT-047 (review-queue and feature-flag gates use the same-person check; queue service-token rule), gated as a go-live condition (High 3, Medium 2 queue part).
- docs/decisions/ADR-0085-token-kind-and-session-id-claims.md: records the above and PLT-047.

## Decisions
- High 3 is a gated follow-up row (the partner's stated alternative), since both gates live in files outside this PR.

## Delegated tasks
- Advisor (Opus, read-only) on 8768a1a3: NO-GO for one gap (MFA whole-row write) plus audit naming (apply_intent, apply_failed); both fixed in the next commit. Rest sound; PLT-047 a fair gate.

## Tokens or cost
Unknown.

## Next step
Partner re-review; founders accept ADR-0085; PLT-047 before either gate goes live with staff links.
