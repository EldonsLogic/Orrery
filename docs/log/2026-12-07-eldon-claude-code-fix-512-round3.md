# Session log: fix-512-round3

Date: 2026-12-07
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-088

## Summary
Fixed PR #512 fix-check findings N1 parts (2) and (3) and N4: the SA and AE exclusion now cites a new Proposed ADR-0104 that carries the `Excluded markets: SA, AE` header line, and the HTML-comment rule is documented.

## Files touched
- docs/decisions/ADR-0104-sa-ae-excluded-from-sold-scope-until-release.md: new, Status Proposed; records ADR-0076 item 2 with the header line the check parses; no new design.
- docs/decisions/INDEX.md: ADR-0104 row.
- docs/specs/phase-exit-criteria.json: `excluded_markets` SA and AE values cite ADR-0104 first (the check uses the first ADR id in the value). Markets unchanged.
- scripts/phase_exit_check.py: N4, docstring and message name the HTML-comment rule.
- docs/GATES.md: N4, an HTML comment in the ADR header voids the exclusion.
- scripts/tests/test_phase_exit_check.py: test that both real entries cite ADR-0104 and that its real header excludes SA and AE when Accepted and nothing when Proposed. The test does not pin today's status, so accepting ADR-0104 keeps it green (follow-up commit after review).

## Decisions
- Interim choice, pending Eldon's decision (not decided here): keep SA and AE in `excluded_markets`, bound to the Proposed ADR-0104. The check fails closed, so SA and AE rows keep blocking their gates until both founders accept ADR-0104 (RULES 48). Reversible: accept ADR-0104, or remove the two entries by founder decision.
- `python3 scripts/phase_exit_check.py --phase G0 --skip-run` (exit 1) still reports both lines, now naming ADR-0104:
  - excluded market SA cites ADR-0104, which is not one Status: Accepted header line with an Approved by line and an Excluded markets header line that lists this market, or its header contains an HTML comment; its rows are not skipped
  - excluded market AE cites ADR-0104, (same text)

## Tokens or cost
Unknown.

## Next step
GOV-088: Eldon decides N1 route (accept ADR-0104 with the partner, or another route); Low 6 (CMP-020, CMP-033) waits on the partner's dispositions.
