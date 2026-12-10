# Session log: qa-025-done-flip

Date: 2026-12-10
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: QA-025,QA-014

## Summary
Docs only: QA-025 flipped to `done`, and the #668 Table finding added to the QA-014 audit spec as A-13. QA-014 stays `doing`.

## Files touched
- docs/PLAN.md: QA-025 `doing` to `done`
- docs/specs/qa-014-accessibility-audit.md: A-13 row (WCAG 2.1.1, table wrapper, fixed in #668, open question on the tab stop), counts, and an A-13 line under "Not verified"

## Why QA-025 is done
The row's done test has three parts:
1. Something reads `tier1` and `tier1_sha` for the PR head: `scripts/read_tier1.py` (#646, merged).
2. It checks the PR file list for `.github/`: same script.
3. A live run is logged: PR #668 was an eligible screen-only PR (`web/app/src/ui` plus a new log). The reader read it while it was open, on head `0dee5165`, and returned `tier1=ok`. The run is logged in [2026-12-10-eldon-claude-code-qa-025-live-run-table-region.md](2026-12-10-eldon-claude-code-qa-025-live-run-table-region.md).

The final head of #668 (`45b713c6`, a log-only commit) was not read before the merge; the reader then reported "PR is closed". The row asks for a logged live run, not a read of every head, so this does not block the flip. It does mean #668's merge was not shown to be Tier 1 on its final head.

## Decisions
- None. Open question for Eldon (in the spec, A-13): every table now has one extra tab stop, even when it does not overflow.

## Tokens or cost
Unknown.

## Next step
QA-014: human screen-reader and real-browser checks (spec "Not verified"), including A-13.
