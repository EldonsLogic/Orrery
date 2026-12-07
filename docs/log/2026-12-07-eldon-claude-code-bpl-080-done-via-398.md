# Session log: bpl-080-done-via-398

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / claude-sonnet-5-5
Plan IDs: BPL-080

## Summary
BPL-080 is delivered by this PR (#398, line-by-line item 43): an integration added or removed, its connector or direction changed, and any change to its mappings are `compliance` in bpdiff, and the compiler copies that risk into the artifact. Checked on head 46cbf552: `tests/diff`, `tests/compiler` and `tests/compiler_snapshots` pass (539 passed). The row was already `done` here; this adds the evidence to its text.

## Files touched
- docs/PLAN.md: BPL-080 row text gets the evidence (files and tests in #398).
- docs/log/2026-12-07-eldon-claude-code-bpl-080-done-via-398.md: this log.

## Decisions
- None. Severity ladder unchanged, so no ADR. Every integration add (in, out or both) is compliance, which is stricter than the row's "outbound".

## Tokens or cost
Unknown.

## Next step
None for BPL-080; it closes when #398 merges.
