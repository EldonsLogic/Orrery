# Session log: row-audit-renumber-490b

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: CMP-047, BPL-087

## Summary
ID collision fix: BPL-080 is used by #396 and #398 (one row, compiler classifies outbound integrations) and by this PR (factory drafter tier check). #396, the lowest PR number, keeps it. This PR's row is renumbered BPL-087, the next free BPL ID, and this PR's own log is updated too. CMP-055 stays with this PR (#490 is below #512, which renumbers its row). No code changed.
