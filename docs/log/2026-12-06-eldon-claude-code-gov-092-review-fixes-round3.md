# Session log: gov-092-review-fixes-round3

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-092

## Summary
Fixed the partner's open #530 review findings on the market-release tag guard (rounds of 2026-12-05): merged the base `gov-088-market-release-status` (#512) into the branch, then, test first, made the guard read committed snapshots, require the cited ADR to state the row's resulting tag, parse fences and comments in source order, and use one tag parser.

## Files touched
- `scripts/phase_exit_check.py`: `parse_tag` is the one tag parser (a row with two tag mentions is malformed and reads as untagged, so it is never skipped); `_live_text` is a line scanner in source order (a mixed or shorter marker does not close a fence; a fence marker inside a comment is plain text); `tag_change_problems` needs an Accepted ADR line `Market tag: <ID> -> <markets | none>` matching the row's head tag; `tag_guard` reads PLAN.md, the logs added between the base and HEAD, and the ADRs from the HEAD commit; `--draft` reads the working tree, prints DRAFT and exits 2 on a pass.
- `scripts/tests/test_phase_exit_check.py`: four new tests (written first, all four failed before the fix); existing tag-guard tests moved to the new ADR line and to `draft=True` where they edit the working tree.
- `docs/GATES.md`, `.github/workflows/ci.yml`: wording for the ADR line and the committed-snapshot basis.

## Decisions
- "Cover the change" is made checkable by a fixed ADR line `Market tag: <ID>[, <ID> ...] -> <SA[, AE] | none>`. A rewritten Item under a kept tag needs the same line with the kept tag; whether the rewrite fits the decision stays the reviewer's call. This changes a gate criterion: both founders' written agreement under RULES 48 is still needed and is not recorded here.
- Consequence for #512: ADR-0076 names the rows but has no `Market tag:` lines, so #512's tags need an Accepted ADR (a new one, since accepted ADRs are not edited) with those lines plus a `Market tag change` log line before the CI guard passes.

## Checks
- `scripts/tests/test_phase_exit_check.py`: 33 passed; `scripts/tests/`: 186 passed.
- `python3 scripts/phase_exit_check.py --tag-guard` at this head: FAIL on #512's 20 newly tagged rows (CMP-004 ... PLT-044), the same rows as the failing CI `pr-log-gate` run 47558277491; expected until #512 lands its records.

## Follow-up (independent Opus read of 7a74be39)
- `ADR_TAG_LINE` allowed any indentation, so an indented code block (4+ spaces or a tab) in an ADR counted as a live `Market tag:` line. Now at most 3 leading spaces; test `test_an_indented_code_block_in_the_adr_does_not_cover` (failed first). `test_phase_exit_check.py` 34 passed.

## Tokens or cost
Unknown.

## Next step
- Founders: written agreement on the GATES.md criterion change (RULES 48); Eldon's line-by-line reread of this delta (Tier 3).
- GOV-088 (#512): add the ADR with `Market tag:` lines and the log line; GOV-093 planted-PR proof after that.
