# Session log: erp-045-round-1-fixes

Date: 2026-12-07
Author: partner
Tool and model: claude-code, Claude Sonnet 5.5 (implementation sub-agent), with an advisor model consulted before the approach and before done
Plan IDs: ERP-045

## Summary
Fixed the four round-1 review findings on PR #570 (Codex, verdict CHANGES): `record_event_sink` must now be exactly one of a code-owned set of reviewed sink entry points (`_REVIEWED_SINKS`, shipped empty), only a missing key or `null` counts as unset, the README states the new rule, and the refusal tests prove the outbox lock is never taken.

## Files touched
- `apps/engine/change_engine/change_engine/adapter/record_events.py`: replaced the package-wide `_SINK_PATH` pattern with `_REVIEWED_SINKS: frozenset[str] = frozenset()` defined beside `_check_sink_path`. The check is a type check, then exact membership, so any other callable in the package (for example the Phase 0 proof, which imports ERPNext when called) is refused before any import, tenant lookup or lock. The unset branch is now `if sink_path is None`; `""`, `0`, `false` and empty containers are refused with the error naming the value. The error text says "reviewed change_engine sink entry point".
- `apps/engine/change_engine/change_engine/tests/test_erp_009_record_events.py`: the `sites` fixture patches `_REVIEWED_SINKS` to hold the fake test sink `change_engine.test_sink.append` (the subprocess test sets its own); the refused list gains the proofs callable, `outbox_metrics`, the old positive path, a Cyrillic look-alike, whitespace and case near-misses of the test sink, and `""`, `0`, `False`, `[]`, `{}`; the refusal test records every query and asserts no `GET_LOCK` or `RELEASE_LOCK`; new tests pin the shipped allow-list as empty, show the allow-listed path is called, and show missing or `null` keeps rows pending without a load.
- `apps/engine/change_engine/README.md`: the sink sentence now documents the exact allow-list, that none ships today (leave unset), that any other value including `""`, `false`, `0` is refused every tick before import or lock, and that rows stay pending.

## Findings fixed
- Medium, `record_events.py` package-wide check: fixed (exact allow-list, empty).
- Low, falsy values treated as unset: fixed. This follows the coordinator's brief (only missing or `null` is unset). The reviewer had suggested keeping `""` as unset; the stricter reading was chosen and `""` moved from the unset test to the refused list.
- Low, README line 46 stale: fixed.
- Low, refusal test did not prove no lock: fixed, plus the Unicode look-alike and falsy cases the reviewer asked for.

## Tests
- `PYTHONPATH=apps/engine/change_engine:services/blueprint/events:. python -m pytest apps/engine/change_engine/change_engine/tests/test_erp_009_record_events.py -q` (scratch venv, Python 3.12, pytest, Pydantic v2): 55 passed (44 before).
- Mutation check 1: the new tests against the previous guard (regex only): 8 failed (proofs path, `outbox_metrics`, old positive path, `""`, `0`, `False`, `[]`, `{}`), 47 passed.
- Mutation check 2: guard moved after `GET_LOCK` (with release on refusal, `get_attr` still after it): 27 refusal cases failed on the lock assertion.
- `python3 scripts/check_repo_hygiene.py`: Repo hygiene OK (2653 files checked).

## Decisions
- None new. The allow-list ships empty: no reviewed sink exists in `change_engine` today, and a fake test path must not be pre-approved in production code.

## Tokens or cost
Unknown.

## Next step
- A durable in-namespace sink is still missing: a follow-up row (coordinator to open) to implement, review and add one `change_engine` BPL-011 adapter to `_REVIEWED_SINKS` before delivery is enabled (Q-309). Real-bench `frappe.get_attr` resolution stays unverified until then.
- Round-2 cross-model review of PR #570, then ERP-045 `done`.
