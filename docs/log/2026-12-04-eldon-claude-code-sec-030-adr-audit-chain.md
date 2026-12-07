# Session log: sec-030-adr-audit-chain

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: SEC-030

## Summary
Wrote ADR-0092 (Proposed) for the audit chain format `seshna.audit.v1`, tenant scope and head anchor that PR #507 defined provisionally, as Eldon asked after Sam's #507 review item 6. Stacked on #507 (branch `sec-030-audit-store-port`).

## Files touched
- docs/decisions/ADR-0092-audit-chain-format-tenant-scope-head-anchor.md: new ADR.
- docs/decisions/INDEX.md: row for ADR-0092.
- docs/open-questions.md: Q-767 to Q-771 (floats, tenant-less events, off-box signed head, idempotency key, server-set time and actor).

## Delegated tasks
- Advisor review (Opus, read-only) of the ADR before finishing; result in the PR description.

## Decisions
- ADR-0092 (Proposed). ADR number checked against main and every open PR branch (ADR-0091 is #515); Q numbers checked the same way (Q-754 is on #502).

## Tokens or cost
Unknown.

## Next step
Sam's security review and Eldon's line-by-line on the ADR PR; SEC-008 writes its own ADR answering Q-769 (Q-767, Q-768, Q-770 and Q-771 were answered in Eldon's line-by-line review).

## Follow-up 2026-12-05: Eldon's line-by-line changes (fix-519)
- Merged the #507 branch (which already contains main) into this branch; INDEX.md in ADR number order, open-questions.md keeps both sides.
- Applied Eldon's 11 requested changes (review comment 7424930938, head 89aff1fa): domain stored per row (1.5); floats refused (2.1, 2.2, 2.4); Tool API section 4 step 1 and canonical tenant id from identity (3.2); staff and break-glass to tenant chain plus reserved platform chain (3.3); `key_id` and algorithm signed, write-once export location, gap or missing export fails (4.3); 4.4 residual actor reworded; idempotency key hashed in v2 with a per-tenant unique index (5.2); v1 tests-only until a v2 ADR (5.4); 6.2 single append routine.
- Renumbered this PR's questions Q-755..Q-759 to Q-767..Q-771 (Q-763..Q-766 are taken by #393, #409 and #479; Q-755 also by #490). Q-767, Q-768, Q-770 and Q-771 resolved; Q-769 stays open.
- Not in this PR's paths: #507 must still change `_check_json` to refuse floats and its `1.5` vector to the string `"1.5"` (2.2).
