# Session log: gov-088-exclusion-record

Date: 2026-12-16
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: GOV-088

## Summary
GOV-088 part (a): the checked record of excluded markets and its fail-closed check in `scripts/phase_exit_check.py`, tests first; part (c): the tag guard prints the resolved base SHA on a fail too, and its CI proof on test PRs. The row stays `doing`: the founders' hash record and the pass half of the CI proof need founder action (below).

## Files touched
- scripts/phase_exit_check.py: `excluded_markets_hash` (sha256 of `excluded_markets` as canonical JSON: sorted keys, no spaces, UTF-8), `exclusion_record_problems` (one entry per excluded market and none for any other; the ADR the criteria cite, one readable Accepted file whose `Excluded markets:` line lists the market; approver both founders, each named on its `Approved by:` line; the recorded hash equal to the computed hash and to the ADR header line `Excluded markets hash: sha256:<hex>`, once, outside fences and comments). In `--phase`, any record problem fails the run and drops every exclusion. New `--exclusion-hash` prints the hash. `--tag-guard` prints the base SHA on a fail.
- scripts/tests/test_phase_exit_check.py: 26 new tests (written first, all failed before the change); the older main skip test stubs the record check.
- docs/specs/excluded-markets-record.json: entries for AE and SA, ADR-0104, approver `eldon, partner` (from ADR-0104's Approved by line), hash `null`.
- docs/PLAN.md: GOV-088 row, state of what is left.

## Decisions
- The founders' agreement the hash binds to is a header line in the Accepted ADR the criteria cite. Accepted ADRs are not edited, so ADR-0104 cannot carry it; no hash exists in any ADR or log today (searched docs/decisions, docs/legal, docs/log). Nothing was invented: the record's hash is `null` and every `--phase` run reports two record problems until a founder acts.
- Founder action needed for (a), in this order and in one PR (the check fails in between): (1) pick the new ADR number; (2) edit `excluded_markets` in `docs/specs/phase-exit-criteria.json` so SA and AE cite it, in their final wording (a criteria change, RULES 48; any later edit of that text changes the hash); (3) run `python3 scripts/phase_exit_check.py --exclusion-hash`; (4) write the ADR header with `Status: Accepted`, `Approved by:` naming Eldon and the partner, `Excluded markets: SA, AE` and `Excluded markets hash: sha256:<hex>` from step 3 (at column 0, in a paragraph of plain text: no brackets, backticks, dollar signs, pipes, `<` or `!` in that paragraph); (5) both founders accept the ADR; (6) the record's entries cite that ADR and carry the same hash. Today's hash, with ADR-0104 cited, is sha256:6f6aea1c2f50ced9de44543df9d78f0dee385c86de0370392d737b25ab79579b. Until then every `--phase` run fails, the G0 exit included, and the SA and AE rows block their gates again.
- Pass half of the (c) proof not run: it needs an Accepted ADR with a `Market tag: <ID> -> <tag>` line, and none exists. A planted ADR marked Accepted would be an invented founder acceptance, so it was not made. It can be proven on the first real tag change with a founder-accepted ADR, or on a test PR with a fixture ADR if both founders say so.
- RULES 42 security review (Sonnet, a different model from the author's Opus) of commit 7859ee16: no Blocker or High. Medium 1 (a hash line inside a link title, a multi-line code span, math or a blockquote counted) fixed: the line counts only at column 0 in a paragraph of plain text. Low 1 (a lone surrogate in `excluded_markets` crashed the hash) fixed: reported as a problem. Not rated, left as is: the approver check is a word match on the ADR's Approved by line, so it needs an ADR edit, which the other founder reviews. Seven tests added for these, written before the fix (six failed before it; the indented-line case already passed).
- Security review finding from this session's own reading (recorded, not fixed): the tag guard reads ADRs at HEAD, so a PR can add its own ADR marked Accepted and cover its own tag change. The control is the other founder's review of any new ADR in the PR.

## CI proof (part c)
- Fail half, proven: test PR #758 (draft, stacked on #757's commit 23ee5b72, closed unmerged) changed LEG-011's tag from SA to SA, AE with no `Market tag change` line. CI run https://github.com/EldonsLogic/Orrery/actions/runs/49875998156 (job https://github.com/EldonsLogic/Orrery/actions/runs/49875998156/job/153698647708): the pr-log-gate job failed at the market-release tag guard step only (the log, lane guard and trail check steps passed). The step printed the LEG-011 problem and `FAIL  market tag guard (base 5fe3e69ddd64a6fc57890c711542b4bb613c594d)`, which is the origin/main tip at run time; the checkout is the PR's merge commit, so the merge base is main's tip.
- Pass half, not run: it needs an Accepted ADR with a `Market tag:` line (see Decisions).

## Tokens or cost
Unknown.

## Next step
GOV-088: the founder action above for (a); the pass half of the (c) proof.
