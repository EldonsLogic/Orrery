# Session log: gov-092-market-tag-guard

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-092

## Summary
New row GOV-092 (Eldon's item 2 on #512, review-512 finding M1): the market-release tag counts only at the end of an Item with word boundaries, any other tag-like text is reported as malformed, and `phase_exit_check.py --tag-guard` flags every tag edit against the merge base with main unless a new session log cites an ADR for it. Stacked on #512 (branch gov-088-market-release-status).

## Files touched
- scripts/tests/test_phase_exit_check.py: 6 new tests written first (red before the code): word boundaries, planted bad tags (7 variants), real plan has no malformed tag, base/head tag diff, log-line rule, tag guard against a temp git repo (fails closed on an unreadable base).
- scripts/phase_exit_check.py: leading word boundary on the tag; `malformed_tag_problems`, `market_tag_changes`, `tag_change_problems`, `tag_guard`, `--tag-guard [--base REF]`; the guard is one of the exit-run checks; malformed tags are reported in every phase run.
- docs/GATES.md: Market release section names the end-of-Item rule and the tag-change line.
- docs/PLAN.md: row GOV-092 (eldon, G0, depends GOV-088, doing).

## Decisions
- GOV ID: GOV-090 is taken by #522 and GOV-091 by #458 (checked every open PR diff), so this row is GOV-092.
- Tag edits are allowed only with a line starting `Market tag change` (IDs, then an ADR in brackets) in a session log added since the base; the ADR must have a file in docs/decisions but need not be Accepted (tagging alone skips nothing; skipping still needs an Accepted exclusion ADR). Only added logs count, since old logs are append-only.
- Not wired into `.github/workflows/ci.yml` (outside this row's paths). Until then the CI control stays the pinned tagged-row test; the guard runs in every exit run and by hand.
- Plan Items can no longer say `Market release` followed by a colon in prose; GOV-092's own Item was reworded for that reason.

## Review
- Advisor (Opus, read-only) on the first diff: nothing blocking. Applied: `--base` may not be older than the merge base with origin/main (else other PRs' logs could cover an edit); `--tag-guard` returns plan parse errors (duplicate IDs); a `- ` bullet before the line is accepted; GATES.md says the exit-run guard compares main with itself, so the PR-time control is the pinned test until CI runs the guard; new test for committed vs edited logs and duplicates. Not applied: requiring an Accepted ADR for the tag-change line (Eldon to decide in line-by-line).

## Tokens or cost
Unknown.

## Next step
- Follow-up row: run `phase_exit_check.py --tag-guard` in CI (ci.yml, base = PR base SHA). While this PR is stacked on #512 the guard against origin/main lists #512's 20 new tags; it passes against #512's head and will pass once #512 merges.
- Tier 3: Eldon's line-by-line review and the partner's review.

## Fix round: Fable review of #530 (fix-fable-a)
- Medium 1: `--base` now accepts only the merge base with origin/main (resolved with `rev-parse`); `--base HEAD` fails, and every PASS line prints the full resolved SHA. Test with fake git answers.
- Medium 2: the cited ADR must be `Status: Accepted` and name the row ID or a market of the change (whole word); log lines inside fenced code blocks (``` or ~~~, unclosed counts to the end) and HTML comments are ignored. Tests for Superseded, unrelated, fenced and commented lines.
- Medium 3: `market_tag_changes` also reports a tagged row whose Item text changed under a kept tag, and an untagged row that was deleted; both need the same log line. Cost: any wording edit to a tagged row now needs a line and an Accepted ADR (intended; flag in line-by-line if too heavy). A digest pin in `TAGGED_ROWS` was the alternative and was not chosen.
- CI wiring: new row GOV-093 (todo) holds the `ci.yml` step with `fetch-depth: 0`. Not wired in this PR (ci.yml is outside it).
- Not changed (Low): file names with spaces and non-UTF-8 logs still fail closed.
- Tests: scripts/tests 182 passed.
