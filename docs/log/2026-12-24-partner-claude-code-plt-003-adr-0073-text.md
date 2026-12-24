# Session log: plt-003-adr-0073-text

Date: 2026-12-24
Author: partner
Tool and model: claude-code, Claude Opus 5.5 (implementation sub-agent of the coordinator)
Plan IDs: PLT-003

## Summary
ADR-0073 (tenant identity from a one-row site binding, and a dedicated deployment connection) stays Proposed; its text now records the founder answers already given and names every conflict with ADR-0040, ADR-0041, ADR-0068 and ADR-0070. The first round changed no design; fix round 1 (below) adds (P) proposals for the open points.

## Files touched
- `docs/decisions/ADR-0073-change-engine-tenant-identity-from-durable-config.md`: header note on line-number base; B1 (Q-311 answered by both founders, ADR-0099 1.1 and 1.2); Context note on what main does at `4dc65d44`; Q-687 and Q-688 partner agreement in 1.8, 2.5 and the questions; the partner's acceptance of the 3.2 (with 3.7) and 3.6 residuals, Eldon's acceptance named as open; section 7 amendment note; Revision 4 table.
- this log.

## Decisions
- None taken here. Recorded only founder answers found in their sources: PR #374 comment 7218124363 (Q-311), PR #380 comments 7203371297 and 7203464866 (Eldon's Q-684 to Q-688), PR #380 comment 7218593530 (partner accepts 3.2 and 3.6), the Q-687 and Q-688 rows in `docs/open-questions.md` and `docs/log/2026-11-26-partner-claude-code-partner-g1-sprint.md` (partner agrees with Eldon's answers). No partner comment on #380 itself records the Q-687 and Q-688 agreement.
- (Superseded by fix round 1 below: four open points now.) Section 7 had five open points, each with a (P) recommendation only: (1) who creates the journal tables (ADR-0070 1.1 engine patch and 2.5 DDL step, against ADR-0073 3.8 and CE11-T27); (2) which database identity creates the binding triggers (ADR-0040 item 13, `S05` only); (3) the ownership marker as a fourth tenant-id carrier (ADR-0040 item 13); (4) `siteId` rotation on an in-place restore through `rebind_site`, and the expected old tuple after it (ADR-0068 item 3); (5) the binding table built by provisioning, not by ADR-0068's engine row (item 27).
- Also recorded: the partner's agreement to Q-684 to Q-686 (rows in `docs/open-questions.md`); the in-site `siteId` copy governed by Q-684 over ADR-0068 item 0.1.

## Checks
- check_docs: 0 errors, 1 warning (pre-existing broken link in a 2026-12-07 log); scan_secrets: 0 hits; check_repo_hygiene: OK; check_plan_independence: OK. Run twice, after each round of edits.

## Fix round 1 (review of #964 at 5fcb8477, Claude Opus 5.6)
- Fixed M1 to M4 and L1 to L7 in the ADR, by text only; Status stays Proposed; no founder answer added.
- M1: the partner's rule "never kill change-engine connections" conflicts with ADR-0070 item 1.9's forced `KILL CONNECTION`; named as an open conflict, runbook line held.
- M2: (P) record-once rule for store tables in provisioning (a recorded table that is missing refuses, nothing is recreated); one-time journal-table step; the CE-SEC-013 freeze no longer creates an absent old table (ADR-0070:173 and :188 named, not edited).
- M3: checked `docs/PLAN.md` at origin/main `66385b663`: CE-SEC-011 done, slice 2 is CE-SEC-017, CE-SEC-013 depends on CE-SEC-012 only. Depends to add listed for the coordinator in section 6.
- M4: (P) every rebind after ADR-0068 writes a new `site_id`, minted once per workflow, stored as pending, marked filled after the `COMMIT`, reused on retry; the expected old row defined; control-plane id history open.
- Open points for the founders are now four: journal tables and the freeze, the trigger login (waits for a standalone SQL probe on the pinned MariaDB, not run), the new id on rebind, and the kill rule. The ownership marker and who builds the `siteId` table are record alignment, not questions.

## Tokens or cost
Unknown.

## Next step
Different-model read of the diff, then Eldon's delta line-by-line review and his acceptance of the 3.2 and 3.6 residuals (PLT-003, CE-SEC-011); then the partner's yes to Accepted.

## Fix round 2 (coordinator brief c248, Claude Opus 5.5; fix-check of #964 at 58ef4d95, Claude Opus 5.6)
- Founder answers recorded: Q-949, Q-950 and Q-951, answered by both founders on 2026-12-24, option 1 each (the partner, verbatim "H. H1. A / H2. A / H3. A", PR #964 comment 8031116450; Eldon, PR #964 comment 8032610385, quoted word for word in the ADR). Only the principle each question asked is written as decided; the mechanisms this ADR built around them (record-once rule, repair, migration precondition, pending and filled ids, lease rule, test benches outside the kill rule) stay (P) for Eldon's line-by-line read.
- Status stays Proposed: Eldon's line-by-line read and his word on the 3.2 and 3.6 risks are still to come, and Q-952 waits for the bench probe (header line).
- N1 to N5 of the fix-check closed by text (Revision 5 table): the kill trade-off corrected; (P) two approved, logged repairs (a lost table restored from a backup; a record change only for a database that predates the id or the journal tables; with no backup, changes stay stopped) and the Step 3 discard case; a state row without an audit table refuses; CE-SEC-012 and CE-SEC-014 named as waiting; the migration starts only once the journal tables are recorded; the rebind runs under the one-worker lease; T27's migration part moves to CE-SEC-013.
- `docs/open-questions.md` not edited (rows Q-949 to Q-952 are on main, #969); the answer lines for the next plan-edit PR are with the coordinator.
- Decisions taken here: none.
