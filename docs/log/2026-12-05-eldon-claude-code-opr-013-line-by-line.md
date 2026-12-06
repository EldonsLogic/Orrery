# Session log: opr-013-line-by-line

Date: 2026-12-05
Author: eldon
Tool and model: claude-code / opus-5-5
Plan IDs: OPR-013

## Summary
Eldon's line-by-line review of PR #286 at 180db557 (42 items, 16 Risky; an independent second-model review of the Risky items). Eight defects fixed, each test first (10 new tests red, then green). OPR-013 stays `doing`.

## Files touched
- services/operate/runtime/schedule.py: random schedule ids (no cross-tenant count); forbidden verbs and `export` refused in the last segment of multi-dot names; `budget_kind: "period"` on `agent.budget_exceeded`; a schedule disabled, suspended or edited mid-run delivers no drafts (`schedule_changed`); 300 s real-time floor between runs of one schedule; at most 50 drafts per run; defaults comment points at ADR item 6.
- services/operate/tests/runtime/test_schedule.py: 10 new tests; one test no longer assumes the id `sch_1`.
- docs/decisions/ADR-0064 (Proposed): stale "slot's nominal time" sentence removed from item 7 (contradicted item 5 and the code); items 4, 6 and 7 state the new rules.

## Decisions
- None new beyond ADR-0064 refinements (still Proposed).

## Tests
- `pytest services/operate/tests -q`: 946 passed, 1 skipped. `pytest services/blueprint/tests/events -q`: 88 passed.
- check_docs, check_repo_hygiene, check_plan_independence, check_contracts: OK.

## Tokens or cost
Unknown.

## Next step
- Partner Tier 3 review of #286. Left for the host and durable-store slices: a raising clock counts as `run_failed`; `data.at` before the first tick; subject validation on refused changes; ledger pruning; real port refusal type.
