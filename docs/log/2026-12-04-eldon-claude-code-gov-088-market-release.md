# Session log: gov-088-market-release

Date: 2026-12-04
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-088

## Summary
GOV-088: Saudi and UAE rows get a market-release status (`Market release: SA|AE` in the Item) that `scripts/phase_exit_check.py` skips at gate exits while the market is excluded in writing; rows that serve every market are split; the ZATCA evidence lines move to a new `SA-release` entry; `AE-release` added. Stacked on PR #500 (plan-flips-2, GOV-078 done).

Agreement basis (RULES 48): partner's written agreement on PR #392, 2026-12-03 ("ok i agree", agreement on GOV-088, re-pointing CMP-013, CMP-019, CMP-025, PLT-010 and the exit evidence, and on Eldon as owner); ADR-0076 item 3 (partner round-3 APPROVE) names the other Saudi and UAE rows tagged here. Eldon owns GOV-088 (his decision of 2026-12-03). The partner's review of this PR is the final check on the wording.

## Decisions
- `phase_exit_check.py` skips market-release rows: a row tagged `Market release: <markets>` does not block its gate when every market it names is in `excluded_markets` in `docs/specs/phase-exit-criteria.json`, each with the ADR that excludes it (SA and AE, ADR-0076 item 2). This is how a row excluded in writing stops blocking its gate.
- A gate row that depends on a market-release row is reported by the exit check (re-point it).
- A phase with `"market"` (SA-release, AE-release) needs every row tagged with that market done; removing a market from `excluded_markets` needs both founders in writing and an ADR.
- Rows that also serve Egypt or Qatar are split, never tagged (rewording alone is not enough, ADR-0076 item 3).

## Affected rows
| Row | Owner | Old gate, Depends | New gate, Depends | Market status |
|---|---|---|---|---|
| LEG-007 | eldon | G1, LEG-003 | unchanged | SA release |
| LEG-011 | eldon | G2, LEG-010 | unchanged | SA release |
| CMP-004 | partner | G1, CMP-003,CMP-033,SEC-002 | unchanged | SA release |
| CMP-007 | partner | G2, CMP-004,PLT-003 | unchanged | SA release |
| CMP-008 | partner | G2, CMP-004,QA-001 | unchanged | SA release |
| CMP-010 | partner | G2, CMP-006 | unchanged | SA release |
| CMP-011 | partner | G3, CMP-009 | unchanged | AE release |
| CMP-012 | partner | G3, CMP-011 | unchanged | AE release |
| CMP-013 | partner | G3, CMP-010 | unchanged (named Saudi zakat report) | SA release |
| CMP-014 | partner | G3, CMP-012 | unchanged | AE release |
| CMP-015 | partner | G3, ERP-038 | unchanged; Egypt and Qatar only | gate row |
| CMP-016 | partner | G3, CMP-015 | G3, CMP-057 | SA release |
| CMP-018 | eldon | G3, CMP-001 | unchanged | SA release |
| CMP-019 | eldon | G0, CMP-001 | unchanged; Egypt and Qatar review | gate row |
| CMP-025 | partner | G2, CMP-023,CMP-013 | G2, CMP-023; fiscal year for every market | gate row |
| CMP-048 | partner | G3, CMP-015 | unchanged; Egypt and Qatar | gate row |
| CMP-049 | partner | G3, CMP-013 | unchanged | SA release |
| PLT-010 | partner | G3, PLT-009,CMP-019 | unchanged; Egypt and Qatar routing | gate row |
| GTM-015 | eldon | G5, CMP-011 | unchanged | AE release |
| CMP-055 (new) | eldon | - | G0, CMP-001 (Saudi hosting rules, from CMP-019) | SA release |
| CMP-056 (new) | partner | - | G3, CMP-025,CMP-013 (zakat period, from CMP-025) | SA release |
| CMP-057 (new) | partner | - | G3, CMP-015 (Saudi and UAE payroll files, from CMP-015) | SA, AE release |
| CMP-058 (new) | partner | - | G3, CMP-048,CMP-057 (Saudi and UAE payroll module, from CMP-048) | SA, AE release |
| PLT-055 (new) | partner | - | G3, PLT-010,CMP-055 (Saudi routing rules, from PLT-010) | SA release |
| INF-001 | partner | G1, LEG-003,CMP-019 | unchanged; CMP-019 is now the Egypt and Qatar review | gate row |

Exit evidence: G1-2 and G1-5 (GATES.md and the criteria JSON) point the ZATCA sandbox and the ZATCA vendor-certification answer at SA-release-1 and SA-release-2; G3-4 already reads per sold market and is unchanged.

Left out, needs the partner's agreement: CMP-020 (partner, G4, regulation change watcher) depends on CMP-008 (SA release); the exit check now reports it at G4. It is not in the recorded agreement, so it is unchanged. CMP-033 (partner, G1, doing: wrap, fork or rebuild the ZATCA app) is ZATCA-only and untagged, so it still blocks G1 for Egypt and Qatar; not in ADR-0076 item 3's list or the recorded agreement, so unchanged; proposal: tag it `Market release: SA`.

## Files touched
- docs/PLAN.md: rows above, GOV-088 doing
- docs/GATES.md: G1 lines, new Market release section
- docs/specs/phase-exit-criteria.json: excluded_markets, G1-2, G1-5, SA-release, AE-release
- scripts/phase_exit_check.py: market-release skip, dependency check, market phases
- scripts/tests/test_phase_exit_check.py: four tests

## Checks
Advisor (Opus, read-only) review: no blocking findings; flagged CMP-033.
check_docs, check_repo_hygiene, check_plan_independence, scan_secrets PASS; scripts/tests 165 passed.

## Tokens or cost
Unknown.

## Next step
Partner reviews (Tier 3, line by line); CMP-020's dependency on CMP-008 and CMP-033's market status need the partner's written answer; GOV-088 stays `doing` after merge and closes only once both are answered. The partner is also asked to confirm in writing that they own the new rows CMP-056, CMP-057, CMP-058 and PLT-055.

## Review fixes (independent Opus review, 3 Medium, 3 Low)
- M1: the `Market release:` tag must end the Item and name whole codes (anchored regex); tests added.
- M2: an `excluded_markets` entry without an ADR reference is ignored (its rows keep blocking) and reported; tests added.
- M3: GOV-088 stays `doing` after merge until the partner answers on CMP-020 and CMP-033 (Next step updated).
- L1: GATES.md step 1 names the market-release exception. L2: release evidence names its plan rows. L3: ownership of CMP-056, CMP-057, CMP-058 and PLT-055 is asked of the partner on the PR.
- scripts/tests 167 passed; check_docs, check_repo_hygiene, check_plan_independence PASS.
