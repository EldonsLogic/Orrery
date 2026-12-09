# Session log: fix-601-renumber-0-3-0

Date: 2026-12-09
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: DSC-033, DSC-031

## Summary
Eldon's decision (2026-12-08): #587 keeps business-operations 0.2.0 and lands first; #601 renumbers to 0.3.0. Done in two steps: a normal commit moves #601's version, vectors (BO-C-050..068 to BO-C-051..069, because #587 owns BO-C-050) and section 11 item numbers (9, 10 to 10, 11), then #587's head (which contains current main) is merged in. ADR-0105 keeps its number (free on main and in every open PR); its file name now says 0-3-0.

## Files touched
- contracts/business-operations.md, .schema.json, -conformance.json, examples: 0.3.0, BO-C-051..069, 0.2.0 default-ignorable refusal kept from #587. The unsupported-version vector now uses 0.4.0 as the newer minor, 0.1.0 and 0.2.0 as older ones.
- docs/decisions/ADR-0105 (renamed to ...-0-3-0-...), ADR-0089, ADR-0096, INDEX.md, record-ownership.md, action-policy-table.md, open-questions.md (Q-830): version and ID references.
- The merge of #587 had hand-resolved conflicts in the files above (not bookkeeping only), so `merge-bookkeeping` stays red on this PR; it needs the re-review of those hunks (ADR-0102 item 7). #587's own three older merges also count in this PR's range until #587 lands.

## Decisions
- None new. Follows the vault decision of 2026-12-08 (#587 first, #601 renumbers). The 2026-12-07 log fix-601-round2 still links the old ADR-0105 file name (logs are append-only; docs check warns, no error).

## Tokens or cost
Not tracked.

## Next step
Sam: re-review the hand-resolved hunks and the renumber (DSC-033). Eldon: line-by-line on the commits after his last one. After #587 merges, merge main again (clean).
