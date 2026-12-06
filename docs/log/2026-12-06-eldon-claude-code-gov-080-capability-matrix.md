# Session log: gov-080-capability-matrix

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-080

## Summary
Wrote the module-by-market capability matrix (`docs/product/capability-matrix.md`) as an unsigned draft: 18 modules by Egypt, Qatar, Saudi Arabia and the UAE, each cell with status, owner, data owner, review tier, outside dependencies and acceptance evidence. GOV-080 stays `doing`: the row also needs both founders' signatures in the file.

## Files touched
- docs/product/capability-matrix.md: new matrix, nine open questions (Q1 to Q9)
- docs/PLAN.md: GOV-080 `todo` to `doing`
- this log

## Decisions
- None recorded. Statuses are proposals for the founders to sign (ADR-0076 item 4). Saudi and UAE cells use a launch status plus a release status (Q1).

## Tokens or cost
Not measured.

## Review
Opus advisor (read-only) found no invented rows; its 12 findings were applied (click-to-accept to proof pending, Saudi and UAE e-signature and UAE zakat shown as proposed exclusions, wrong 'admitted' and GOV-088 wording, gateway claim softened, Q10 on GOV-086 vs DSC-027). The matrix is drafted ahead of the partner's concurrence on ADR-0076 (PR #557) and is not binding. The GOV-080 row text still says 'blocked until PR #392'; not edited (outside the allowed change list beyond status).

## Next step
Founders answer Q1 to Q9 and sign in the file; then set GOV-080 `done`. Different-model review of the matrix is requested by the coordinator. Missing rows found: corporate tax and withholding worksheets (Q4), click-to-accept build (Q9).
