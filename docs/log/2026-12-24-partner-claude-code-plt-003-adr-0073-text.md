# Session log: plt-003-adr-0073-text

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation sub-agent of the coordinator)
Plan IDs: PLT-003

## Summary
ADR-0073 (tenant identity from a one-row site binding, and a dedicated deployment connection) stays Proposed; its text now records the founder answers already given and names every conflict with ADR-0040, ADR-0041, ADR-0068 and ADR-0070. No design change.

## Files touched
- `docs/decisions/ADR-0073-change-engine-tenant-identity-from-durable-config.md`: header note on line-number base; B1 (Q-311 answered by both founders, ADR-0099 1.1 and 1.2); Context note on what main does at `4dc65d44`; Q-687 and Q-688 partner agreement in 1.8, 2.5 and the questions; the partner's acceptance of the 3.2 (with 3.7) and 3.6 residuals, Eldon's acceptance named as open; section 7 amendment note; Revision 4 table.
- this log.

## Decisions
- None taken here. Recorded only founder answers found in their sources: PR #374 comment 7218124363 (Q-311), PR #380 comments 7203371297 and 7203464866 (Eldon's Q-684 to Q-688), PR #380 comment 7218593530 (partner accepts 3.2 and 3.6), the Q-687 and Q-688 rows in `docs/open-questions.md` and `docs/log/2026-11-26-partner-claude-code-partner-g1-sprint.md` (partner agrees with Eldon's answers). No partner comment on #380 itself records the Q-687 and Q-688 agreement.
- Section 7 has five open points, each with a (P) recommendation only: (1) who creates the journal tables (ADR-0070 1.1 engine patch and 2.5 DDL step, against ADR-0073 3.8 and CE11-T27); (2) which database identity creates the binding triggers (ADR-0040 item 13, `S05` only); (3) the ownership marker as a fourth tenant-id carrier (ADR-0040 item 13); (4) `siteId` rotation on an in-place restore through `rebind_site`, and the expected old tuple after it (ADR-0068 item 3); (5) the binding table built by provisioning, not by ADR-0068's engine row (item 27).
- Also recorded: the partner's agreement to Q-684 to Q-686 (rows in `docs/open-questions.md`); the in-site `siteId` copy governed by Q-684 over ADR-0068 item 0.1.

## Checks
- check_docs: 0 errors, 1 warning (pre-existing broken link in a 2026-12-07 log); scan_secrets: 0 hits; check_repo_hygiene: OK; check_plan_independence: OK. Run twice, after each round of edits.

## Tokens or cost
Unknown.

## Next step
Different-model read of the diff, then Eldon's delta line-by-line review and his acceptance of the 3.2 and 3.6 residuals (PLT-003, CE-SEC-011); then the partner's yes to Accepted.
