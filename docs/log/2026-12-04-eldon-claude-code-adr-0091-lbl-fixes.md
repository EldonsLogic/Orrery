# Session log: adr-0091-lbl-fixes

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: OPR-014

Task row OPR-022 (PR #472) is not on main yet, so the task trail names OPR-014, as the first log on this branch does.

## Summary
Applied Eldon's line-by-line review of PR #515 (items 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 16, 19, 20, 21) to ADR-0091, its index row and Q-751 to Q-753.

## Files touched
- docs/decisions/ADR-0091-adminclaims-trust-boundary.md: per-process HMAC stamp (Q-751 B); SEC-024, GOV-065, ADR-0047 and ADR-0039 preconditions and the owner permission name; operator claim dropped and the override given to the tenant admin (Q-752 D); one `TenantAdminClaims` type, binding; scoped `admin_field_refused`; clock skew bound; refusal audit with a per-source counter and flood isolation; reveal off until ADR-0047 F2 with a mandatory owner notice (Q-753 B); staff get no text and no override; four new test lines; Consequences fixed ("pilots" removed, PLT-036 corrected).
- docs/decisions/INDEX.md: ADR-0091 row reworded (no operator).
- docs/open-questions.md: Q-751, Q-752, Q-753 marked answered with Eldon's options.

## Decisions
- Eldon's answers (2026-12-04, line-by-line on #515): Q-751 B, Q-752 D, Q-753 B, operator claim dropped. Recorded in ADR-0091 (still Proposed).
- Reconciliation: with the operator gone and Q-752 D, the item 7 split becomes one `TenantAdminClaims` type with no role field, accepted by list and the override; the requested test "a TenantAdminClaims is refused by the override" is restated as "no other claim type and no staff or operator path reaches the override".
- Verified: OPR-023 and PLT-036 are not on origin/main; both rows come from #472 (PLT-036 also #468). PLT-036 is the contract minor versions (adds `memory.*` events and `audit_unavailable`), not the strict sink; the strict sink is part of OPR-023 (Q-390). SEC-024 and GOV-065 are on main. No PLAN.md row added (adding OPR-023 or PLT-036 here would duplicate #472).
- Verified against #472 head 2a91c138: `admin_list` already audits `memory.admin_listed` before returning and refuses with `audit_failed` on a sink fault (test line 488), so the "list must too" line was dropped.

## Tokens or cost
Unknown.

## Next step
Partner review and security review of ADR-0091; #472 updates the OPR-023 row (drop the operator override, add SEC-024 and GOV-065 to Depends) and moves `allow_one_purge` to the tenant admin (OPR-022, OPR-023).
