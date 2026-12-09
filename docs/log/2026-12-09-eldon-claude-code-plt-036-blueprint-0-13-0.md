# Session log: plt-036-blueprint-0-13-0

Date: 2026-12-09
Author: eldon
Tool and model: claude-code (Claude Opus 5.5)
Plan IDs: PLT-036

## Summary
Merged origin/main into plt-036 (#468). Main took Blueprint 0.12.0 (#616, BPL-066 follow-up) with different content from this PR's 0.11.0, so this PR's Blueprint change (typed `money`, Q-372) moves to 0.13.0, the next free minor; 0.11.0 is skipped. No change in meaning beyond the number.

## Files touched
- contracts/blueprint.schema.json: `$id` and `version` 0.13.0 (main's 0.12.0 content kept)
- contracts/blueprint-modules.md: `Version: 0.13.0`; changelog keeps both entries, the PLT-036 entry renumbered 0.13.0 and says why
- contracts/README.md: Blueprint row 0.13.0; manifest 0.3.0, Tool API 0.4.0, error catalog 0.4.0 and events 0.4.0 keep this PR's side
- contracts/tests/test_blueprint_isadmin.py: comment only (names 0.12.0 and 0.13.0)
- docs/decisions/ADR-0084-gov-075-contract-minor-versions.md (Proposed, only in this PR): Blueprint row 0.12.0 to 0.13.0 and the reason line
- docs/decisions/INDEX.md: ADR-0084 row says Blueprint 0.13.0
- docs/PLAN.md: folded list keeps both sides (PLT-044 from this PR; PLT-045, PLT-046 from main)
- services/operate/memory/tests/test_memory_events.py: semantic conflict with main's OPR-022 (#472). The service now emits `memory.store_clock_missing` at startup when no store clock is wired; the PLT-044 test built it without one, so it failed on an unregistered type. The test now wires `store_clock=clock`, the setup every other memory test uses (`mem_helpers.py`). No assert loosened.
- docs/open-questions.md: Q-845, seven `memory.*` types from OPR-022 that the event contract does not register; decision needed before #468 merges

## Checks
check_contracts, check_docs (0 errors, 1 old warning), check_repo_hygiene, check_plan_independence pass; newrows.py: no new rows. Tests: contracts 1141, services/blueprint 3720, services/operate/memory 168, services/operate toolapi 285, all passed.

## Q-845 resolved in this PR (second commit, after the coordinator's instruction)
- Tests first (failed on 7 unregistered types, then passed): `services/operate/memory/tests/test_memory_events.py` checks that every `memory.*` type named in `service.py` (plus the three not yet emittable) is registered, that the admin and purge events as emitted pass the contract (store clock missing, purge halted for both reasons, override used, admin list), and that their data is closed.
- `services/blueprint/events/schemas/data.agent.schema.json`: new `memory_admin_audit` (count, truncated, reason enum `cap_exceeded`/`no_second_clock`/`clock_mismatch`) and `memory_store_clock_missing` (no data), both closed.
- `services/blueprint/events/schemas/types.json`: seven types registered; `memory.store_clock_missing` is platform scope.
- `contracts/events.md` section 3, ADR-0084 events row, `services/blueprint/tests/events/ev_helpers.py` samples; Q-845 marked answered (recommended option, pending the partner's agreement in review).

## Decisions
- 0.13.0 rather than sharing 0.12.0 (option a in the coordinator's conflict note): one number, one schema.

## Tokens or cost
Unknown.

## Next step
Partner (sayegh9) to re-check the renumber on the new head (`git show --remerge-diff <head>` shows the hand edits). Q-845 answered in this PR; the partner confirms the seven registrations in review.
