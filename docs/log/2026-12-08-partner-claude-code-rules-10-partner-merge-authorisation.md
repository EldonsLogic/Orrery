# Session log: rules-10-partner-merge-authorisation

Date: 2026-12-08
Author: partner
Tool and model: Claude Sonnet 5.5 (high); coordinator Claude Opus 5.5; advisor not stated
Plan IDs: GOV-101

## Summary
RULES 10 now records the partner's standing merge authorisation, replacing the placeholder sentence that said the partner's sessions merge only after the partner records it. Docs only; shared file, so Eldon reviews.

## Founder instruction
The partner, 2026-12-08, verbatim: "Yes for the merge rule". This confirms the authorisation the partner gave on 2026-12-07.

## Files touched
- docs/RULES.md:18 (rule 10): replaced only the sentence "The partner's sessions merge their own PRs only after the partner records the same authorisation here; until then the other founder merges." with the partner's standing authorisation (Tier 1 coordination PRs once all checks pass; Tier 2 and Tier 3 once Eldon's APPROVED review is at the current head, required checks pass and no Blocker or High is open; Tier 3 also needs the ADR-0031 record and the RULES 42 security review; explicit merge call at the expected head; no auto-merge for Tier 3). Eldon's authorisation sentence and the rest of rule 10 are unchanged.
- docs/PLAN.md: new row GOV-101 (Governance, G0, owner partner, done) after GOV-093.
- docs/log/: this file.

## Plan ID check
GOV-101 is free: the highest GOV ID on origin/main docs/PLAN.md is GOV-097; across the 65 open PRs, titles and branch names go up to GOV-100 and the added lines of their docs/PLAN.md diffs go up to GOV-100; no remote branch's docs/PLAN.md holds a GOV-1xx ID other than GOV-100.

## Decisions
- None new; this records the partner's decision. The authorisation text names ADR-0102 item 7, which is still Proposed on main; the reference is to the no-auto-merge-for-Tier-3 rule and holds whether or not that ADR is accepted.

## Checks run
- python3 scripts/check_repo_hygiene.py
- pre-commit hooks on commit (trailing whitespace, end of file, secrets scan, repo hygiene and the rest of .pre-commit-config.yaml)

## Tokens or cost
Unknown.

## Next step
Eldon reviews the PR (shared RULES.md); the partner's merge authorisation takes effect once it merges.
