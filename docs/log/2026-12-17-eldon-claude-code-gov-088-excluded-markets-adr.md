# Session log: gov-088-excluded-markets-adr

Date: 2026-12-17
Author: eldon
Tool and model: claude-code, Opus 5.5 (worker); advisor Opus consulted once before the ADR
Plan IDs: GOV-088

## Summary
Did the founder-action steps of PR #757 inside #757 (steps 1 to 4 and 6 of its body): merged `origin/main`, wrote ADR-0127 (Proposed), re-pointed `excluded_markets` to it, recorded the hash in the record; only the founders' acceptance of ADR-0127 remains.

## Files touched
- docs/decisions/ADR-0127-excluded-markets-record-sa-ae.md: new, Status Proposed; header `Excluded markets: SA, AE`, then a paragraph with only `Excluded markets approved by: eldon, partner` and `Excluded markets hash: sha256:1afe2f26e10501096adfdddcaf716e0bb6491938fb08acf67878707e862b7e73`. The approver line cannot carry a "pending" marker (`APPROVER_LINE` and the record-lines-only paragraph refuse it), so pending is stated by `Status: Proposed` and `Approved by: pending`.
- docs/decisions/INDEX.md: ADR-0127 row, Proposed.
- docs/specs/phase-exit-criteria.json: `excluded_markets` SA and AE now cite ADR-0127 first ("ADR-0127 (records ADR-0104 and ADR-0076 item 2): excluded from the sold scope until <M>-release passes"). Same markets (SA, AE), same release condition: a RULES 48 criteria change that needs both founders' acceptance.
- docs/specs/excluded-markets-record.json: both entries cite ADR-0127 with the hash `--exclusion-hash` printed (stored as bare hex, as the check compares).
- scripts/tests/test_phase_exit_check.py: the real-binding test now pins ADR-0127 and also asserts that an Accepted copy of the real ADR-0127 gives no record problems and a Proposed copy does.

## Checks
- `pytest scripts/tests`: 989 passed. `check_docs.py`: 0 errors (1 old warning). `check_repo_hygiene.py`: OK.
- `--phase G0 --skip-run`: the only exclusion problems are ADR-0127 not being Accepted (SA, AE, in both checks); the other two lines are GOV-088 still `doing` and no `Phase exit: G0` log.
- A scratch copy of docs/decisions with ADR-0127 set to Accepted gives `exclusion_record_problems() == []` and `excluded_market_problems() == []`.

## Decisions
- ADR-0127 (Proposed). Acceptance pending from both founders.

## Next step
- Founders accept ADR-0127: change `Status: Proposed` to `Status: Accepted` and replace the `Approved by: pending ...` line with who accepted, when and where (ADR-0104 precedent); set its INDEX row to Accepted. Until then every `--phase` run fails and SA and AE rows block their gates. Note: the check reads `Approved by:` as non-empty only, so a Status flip alone would pass it; the founders' written acceptance is the control.

## Update: acceptance recorded and pending refused
- ADR-0127 set to Accepted with the partner's acceptance quoted verbatim ("A accept ADR-0127", 2026-12-17 ~15:08Z, relayed on PR #757); INDEX row Accepted. Eldon's own acceptance text is not in the ADR; open.
- Sam's Low (#757 review): `_adr_accepted` now refuses an `Approved by:` line that starts with "pending"; test `test_an_approved_by_line_that_says_pending_is_not_accepted` failed first, then passed.
- ADR-0127 Approved by now quotes both founders: Eldon "you have my agreement" (2026-12-17, posted on #757) and the partner "A accept ADR-0127" (2026-12-17 ~15:08Z); the earlier open point on Eldon's acceptance is closed.
