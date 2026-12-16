# Session log: fix-512-n1-n3

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-088

## Summary
Fixed review findings N2 and N3 on PR #512 and corrected the out-of-date statement behind N1; the rest of N1 needs founder action.

## Files touched
- scripts/phase_exit_check.py: `_adr_accepted` splits on `\n` only (strips `\r`) and rejects a header that contains `<!--` (N2); `load_excluded_markets` docstring names the `Excluded markets:` header-line condition (N3).
- scripts/tests/test_phase_exit_check.py: two cases added to the parametrised malformed-line test (exclusion line inside an HTML comment; after U+2028 inside another header line). Both fail on the old checker.

## Correction to an earlier log
- `docs/log/2026-12-07-eldon-claude-code-gov-088-exclusion-binding.md:20` says ADR-0076 is still Proposed and gets the `Excluded markets` line before acceptance. That is out of date: ADR-0076 is Accepted on main without the line, so the checker excludes nothing. Logs are append-only, so the correction is recorded here.

## Decisions
- None. N1 verified at this head: ADR-0076 is `Status: Accepted` with no `Excluded markets` line, and `phase_exit_check.py --phase G0 --skip-run` reports "excluded market SA/AE ... not skipped". Open for the founders: (2) a new Proposed ADR with `Excluded markets: SA, AE` cited first in `docs/specs/phase-exit-criteria.json` (a new file, outside this fix's paths); (3) until it is accepted, accept the two reported lines on every exit run or empty `excluded_markets` here.

## Tests
- `scripts/tests/test_phase_exit_check.py`: 47 passed.

## Tokens or cost
Unknown.

## Next step
GOV-088: founders choose N1 options (2) and (3); partner records Low 6 dispositions.
