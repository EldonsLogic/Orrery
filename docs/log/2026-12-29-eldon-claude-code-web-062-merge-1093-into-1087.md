# Session log: web-062-merge-1093-into-1087

Date: 2026-12-29
Author: eldon
Tool and model: claude-code / claude-opus-5-6
Plan IDs: WEB-062

## Summary
The new head of #1093 (adcab93dd, which holds main at 20bd0bd8d) is joined into #1087 (325054ec5). It is the second of the three merges that bring the judges' demo to main.

## Resolved by hand (the merge commit 37ddb1286; `git show --remerge-diff 37ddb1286` shows exactly these)
- `docs/decisions/INDEX.md`, `docs/legal/licence-register.md`, `docs/open-questions.md`: the rows of both sides, none doubled. Against #1093 this branch adds one row (ADR-0176), one row (Debian with its packages) and two rows (Q-987, Q-988).
- No program code clashed. Against #1093 this branch changes only `services/studio/host/`, `check_proxy.py`, the studio README, `test_host.py` and records.

## Decisions
- None.

## Tests
- `services/studio/tests` on this join: 7,120 passed.
- Web on this join: 3,891 vitest tests, typecheck, lint and build pass.
- `services/discovery`, `services/blueprint`, `services/datasets`, `contracts`, `scripts` and `web` are the same trees as at adcab93dd, where their suites passed today (session log web-062-merge-main-1093).
- `check_docs`, `check_repo_hygiene`, `check_plan_independence`, `check_licences` pass. `check_merge_bookkeeping` skips this merge, because neither parent is on main; it fails on the join of main inside #1093, as named there.

## Tokens or cost
Unknown.

## Next step
#1083 takes in this head. Both sides read the joins.
