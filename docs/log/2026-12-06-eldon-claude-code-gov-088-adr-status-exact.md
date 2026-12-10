# Session log: gov-088-adr-status-exact

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: GOV-088

## Summary
Partner round 3 Medium 1 and Eldon's line-by-line review: an excluded market counted its ADR as Accepted on the first word of the first `Status:` line, so `Accepted with conditions`, a later `Status: Superseded` line, or a `Status:` line with `Accepted` on the next line passed, and an ADR with invalid UTF-8 crashed the check instead of refusing. Now every `Status:` line must say exactly Accepted (at least one line), and undecodable files in ADRs and the criteria file are refused. Tests first (7 failing, now pass). Not done here: binding an exclusion to an ADR about that market (needs founder review, RULES 48), transitive dependencies, malformed tag lint.

## Files touched
- scripts/phase_exit_check.py, scripts/tests/test_phase_exit_check.py

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Not measured.

## Next step
Partner re-review; merge order stays #512 then #530.
