# Session log: gov-088-exclusion-binding

Date: 2026-12-07
Author: eldon
Tool and model: claude-code (Claude Opus 5.5)
Plan IDs: GOV-088

## Summary
Fixes Sam's latest REQUEST_CHANGES on #512 (review 6212963799 at 4e0debd5), finding Medium 1: the exit check now binds an excluded market to the cited ADR's own decision. Before, any Accepted ADR with an `Approved by:` line that mentioned the market passed. Now the ADR header also needs exactly one `Excluded markets: <codes>` line that lists the market.

## Files touched
- `scripts/phase_exit_check.py`: `_adr_accepted(path, market)` requires one header line `Excluded markets: <codes>` (plain SA, AE, EG, QA codes, comma-separated, upper case) listing the market. A second line, a body-only line, qualified text or unknown codes exclude nothing. The loose "market named anywhere" match is removed.
- `scripts/tests/test_phase_exit_check.py`: fixtures carry the line. New tests: an Accepted ADR on UAE payroll that only mentions the UAE does not exclude AE; malformed and repeated lines; a body-only line.
- `docs/GATES.md`: the exclusion rule names the header line.

## Decisions
- Sam offered two ways to close Medium 1: both founders agree to RULES 48 as the interim control, or bind the exclusion in code. This session takes the code binding, which does not depend on that agreement. GOV-098 (a checked record of the `excluded_markets` hash) stays a separate defence against editing the criteria file.

## Founder actions (not done here, outside this PR's paths)
- ADR-0076 is still Proposed. Before acceptance its header needs `Excluded markets: SA, AE`; until then the SA and AE rows keep blocking their gates (fail closed, unchanged from today).
- Low 6 (CMP-020 depends on SA-only CMP-008; CMP-033 is a G1 gate row): partner-owned rows; the partner records the dispositions proposed in `docs/log/2026-12-06-eldon-claude-code-gov-088-founder-decisions.md`.

## Tests
`scripts/tests/test_phase_exit_check.py`: 45 passed.

## Tokens or cost
Unknown.

## Next step
Partner Tier 3 review of #512; then #530 retargets to main (GOV-092).
