# Session log: bpl-071-partner-round-3-fixes

Date: 2026-12-06
Author: eldon
Tool and model: claude-code / opus-5.5
Plan IDs: BPL-071

## Summary
Checked every finding of the partner's three CHANGES_REQUESTED reviews of #505 (heads 353c41b5, e864cc0b, 342ed8d1) against head 342ed8d1. Fixed the two open items inside the PR's paths: the missing-key test now removes `blocksProduction` instead of setting it to None (finding 6), and the BPL-071 row is back to `doing` until the Tier 3 reviews are recorded (finding 8). The rest need a founder decision or a path outside this PR (listed below).

## Files touched
- services/blueprint/tests/build_state/bs_support.py: the owner-approvals fake can drop keys (`drop`).
- services/blueprint/tests/build_state/test_bs_blocks_production.py: missing key refused at approval and at go-live; the None case kept as its own test. Mutation check: a machine that tolerates a missing key fails both new tests (the old None test did not catch it).
- docs/PLAN.md: BPL-071 `done` to `doing`.

## Decisions
- None. Open for the founders: partial coverage of vat, payroll, wps (finding 3); the go-live enforcement point for production eligibility (finding 4, see Q-406 a); closing Q-403 and Q-423 (finding 5, `docs/open-questions.md` is outside this PR's paths); the `contracts/build-states.md` live precondition plus ADR and security review under RULES 42 (finding 2, `contracts/` is outside this PR's paths).

## Tests
build_state, blueprint, discovery and quote suites and the e2e rehearsal (counts in the PR reply); check_repo_hygiene and the docs checks.

## Next step
Founders decide findings 2 to 5; Eldon's Tier 3 line-by-line of this delta; partner re-review.
