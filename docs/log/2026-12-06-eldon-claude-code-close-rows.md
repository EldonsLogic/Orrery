# Session log: close-rows

Date: 2026-12-06
Author: eldon
Tool and model: claude-code (Sonnet 5.5)
Plan IDs: GOV-082, SEC-028

## Summary
Audited the 78 `doing` or `blocked` plan rows and the `todo` rows named in merged PRs or commits (150 rows) against merged PRs and files on main. Two rows have solid evidence and are set to `done`; the rest stay as they are.

## Evidence for the two flips
- GOV-082: PR #443 merged; `docs/decisions/ADR-0038-secrets-management.md` has `Status: Accepted` with Eldon's dated acceptance; sayegh9 approved #443. ADR-0039, ADR-0040 and ADR-0042 stay Proposed, as the row says.
- SEC-028: PR #449 merged the four reviews (`docs/security/adr-0038-security-review.md`, `adr-0039-...`, `adr-0040-...`, `adr-0042-...`), each with conditions and a cross-ADR section (fallback signer conflict checked); PR #453 merged the conditions into the four ADRs. The ADR-0042 Tier 3 line-by-line review is separate, as the row says.

## Not flipped (weak or contrary evidence)
- ERP-029, ERP-033, GOV-055, CMP-005: merged PRs exist, but an earlier audit (#272, b59ef2e7) kept or reset them with reasons that still hold.
- 33 blocked rows wait on ADR-0076 acceptance (PR #392 merged but the ADR is still Proposed). Full table: coordinator file rows-audit.md (outside the repo); the PR description carries the summary.

## Files touched
- docs/PLAN.md: GOV-082 and SEC-028 `doing` to `done` (owner unchanged)
- docs/log/2026-12-06-eldon-claude-code-close-rows.md: this log

## Decisions
- None.

## Tokens or cost
Not measured.

## Next step
Founders accept or reject ADR-0076 (unblocks 33 rows); then SEC-029 can start (depends on SEC-028).
