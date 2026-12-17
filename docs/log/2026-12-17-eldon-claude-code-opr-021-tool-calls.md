# Session log: opr-021-tool-calls

Date: 2026-12-17
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: OPR-021

## Summary
Slice of OPR-021 (Tier 3, tenancy and idempotency): the Tool API call service `toolapi/calls.py` with the durable deduplication store of Q-613 (`toolapi/dedup.py`, sqlite, tenant-scoped, bound to subject and input hash) and the 2-decimal quantity refusal of Q-557 (`toolapi/quantity.py`). No write route is registered; the engine, role check and audit sink are injected ports (synthetic data, local demo).

## Allowed paths (listed before editing)
- services/operate/toolapi/ (new: quantity.py, dedup.py, calls.py)
- services/operate/tests/toolapi/ (new test files)
- docs/PLAN.md (row OPR-021 text only), docs/log (this file), services/operate/README.md (one paragraph)
- scripts/lanes.json is read only; services/operate/ is already Eldon's lane. No web/, report, department-home or stream paths.

## Files touched
- services/operate/toolapi/{quantity,dedup,calls}.py: new
- services/operate/tests/toolapi/test_tool_calls.py: 48 tests, written first (they failed on import before the code existed)
- services/operate/README.md, docs/PLAN.md (OPR-021 row text): notes

## Tests
`python3 -m pytest services/operate/tests -q -n auto`: services/operate and evals: 3275 passed, 13 skipped, 22 xfailed.

## Not done
The recorded-approval store (agent R2 and tainted R1 are always refused). Audit records omit redacted arguments (hash only).

## Decisions
- Open items of OPR-021 checked on origin/main: Q-104, Q-105, Q-108, Q-140 landed (#467, #650, #748, #611). Q-157/Q-162 wiring needs the OPR-004 compile path (OPR-004 depends on ERP-008, the partner's, todo): left. This slice does Q-613 and Q-557 only.
- Role and scope loading is OPR-004: an injected `Authorizer` port is called on every call and on every replay; missing or raising authorizer denies.

## Tokens or cost
Unknown.

## Next step
Q-157/Q-162 once OPR-004 lands; ERP-041 covers the importer and adapter side of Q-557.
