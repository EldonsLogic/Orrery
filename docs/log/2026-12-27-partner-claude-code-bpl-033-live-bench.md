# Session log: bpl-033-live-bench

Date: 2026-12-27
Author: partner
Tool and model: claude-code, author model Claude Opus 5.5 (committed by the coordinator, Claude Opus 5.6)
Plan IDs: BPL-033

## Summary
Slice A of the rest of BPL-033: live proof on the real engine, tests only. Built on the head of #1064 with main merged in (9a1d5ff2). No product file changed.

## Files touched
- `tests/test_bpl_027_fixture_real_adapter.py`: three new bench tests. `test_21`: `sync_members` makes the engine Users, and `_execute_as_caller` binds each call to the caller's own User (proven by the bound User, the row count, the level 2 field and GL Entry; the engine leaves level 1 out even for Administrator). The sales rep gets only its own item, without the level 1 and level 2 fields; the auditor gets the level 2 field but not the level 1 field; GL Entry gives `permission_denied`; a missing, an agent, an unknown and a disabled caller are refused before the call runs (row item 7). `test_22`: a `relation.add` is one Link field to "Supplier" and goes back (soft quarantine, v1) (row item 6). `test_23`: two report names that differ only by an accent (ADR-0161's open question).
- `infra/dev/docker/run_real_bench_ci.py`: `BPL027_MINIMUM_TESTS` 29 to 32.

## Decisions
- The engine's report names use `utf8mb4_unicode_ci`, which folds accents (`my_ordérs` finds `my_orders`). The door asks with the stored name, so an accented spelling of an existing report is refused (`report_not_ours` for the door's own report, `report_plan_only` for the plan's). Gap, pinned and not fixed, for slice D: after a person deletes the plan's `my_orders`, the door makes `my_ordérs` (APPLIED). ADR-0161 says a deleted plan report is refused "for a new name too". `MY_ORDERS ` is refused.
- `test_22` uses price_list, not item: the site record holds no relations list for item, so the plan blocks it (`subject_missing`).
- No managed role reads Item level 1 (`valuation_rate`): `test_21` pins that.

## Evidence
- Local bench, same container path and functions as the CI script (project of my own, torn down after). Full class on a fresh site: 32 tests OK in 240 s, no skips, judged with minimum 32.
- Red, on a copy of the code inside the container (the worktree was not changed), with one line changed per test: the user binding dropped turns `test_21` red; a relation written as text turns `test_22` red; the door asking with the requested name turns `test_23` red (`report_not_ours` instead of `report_plan_only`).
- Offline: BPL-027 module 9 passed, 32 bench tests skipped; bench-runner tests 21 passed. Checks: docs 0 errors, secrets 0, hygiene OK, imports OK.

## Tokens or cost
Unknown. Advisor calls: 2.

## Next step
BPL-033 slice B (Q-960 on the plan path); slice D takes the accent gap above.
