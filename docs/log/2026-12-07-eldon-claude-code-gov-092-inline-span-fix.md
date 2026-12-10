# Session log: gov-092-inline-span-fix

Date: 2026-12-07
Author: eldon
Tool and model: claude-code (Claude Opus 5.5)
Plan IDs: GOV-092

## Summary
Fixes Sam's latest REQUEST_CHANGES on #530 (review 6212964867 at 06514be7), the Low "HTML shown as literal inline code" finding (PARTLY). Merges #512's head `ebc41e93` (its Medium 1 fix: an exclusion needs an `Excluded markets: <codes>` header line in the cited Accepted ADR). That line now counts only outside fences and comments, like every other GOV-092 record.

## Files touched
- `scripts/phase_exit_check.py`: `_has_html` strips CommonMark inline code spans with a scanner instead of a one-line regex. A backslash-escaped backtick opens nothing (the old code skipped the whole line). A span may cross a line break only when every line it touches is a plain paragraph line: not blank, no block marker at the start (HTML block, heading, quote, list, fence, rule, setext underline), no table pipe. Anywhere else the span is not assumed to form and HTML in it still refuses the document (fail closed). In the merge, `_adr_accepted` reads the `Excluded markets:` line from the live text (outside fences and comments).
- `scripts/tests/test_phase_exit_check.py`: a wrapped two-line span passes in a log and in an ADR. An unrelated escaped backtick no longer refuses the line. Five block-boundary cases still refuse. An exclusion line inside a fence or comment excludes nothing.

## Advisor review (Opus, read-only)
- Found two bypasses in the first scanner, both fixed with tests. (1) A backtick inside a link destination or title, a reference definition or an autolink opened a span that CommonMark never forms. Now a backtick that follows an unclosed `](`, a `[x]:` definition or any `<` earlier in its paragraph opens nothing (re-check: a link title or destination can continue on the next line). (2) An indented list line can still start an HTML block. Now a span crosses lines only when no touched line is indented. The advisor also suggested refusing an `Excluded markets:` line inside an HTML wrapper in the ADR header; done. Nothing found in the #512 binding.

## Decisions
- No new decision. The conservative paragraph rule keeps the fail-closed design that the earlier hidden-wrapper findings asked for.

## Still open (founder action, not code)
- `pr-log-gate` stays red at this head by design. The guard reports the 20 tag changes inherited from #512, because no Accepted ADR yet states `Market tag: <ID> -> <SA|AE>` for them (ADR-0076 is Proposed). Eldon's recorded choice (#530, 2026-12-06): option 1, merge #512, retarget this PR to main and rerun. Alternative: accept an ADR with those lines plus a tag-change log on #512.
- `docs/GATES.md:26`: Eldon agreed in writing on 2026-12-07. The partner's written agreement is still owed (RULES 48).

## Tests
`scripts/tests/test_phase_exit_check.py`: 134 passed.

## Tokens or cost
Unknown.

## Next step
Partner Tier 3 review of #512 and #530. After #512 merges, retarget #530 to main and rerun CI (GOV-092).
