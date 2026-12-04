# Session log: qa-018-tenant-acceptance

Date: 2026-12-03
Author: eldon
Tool and model: claude-code / sonnet-5.5
Plan IDs: QA-018,BPL-028

## Summary
Built the QA-018 tenant acceptance harness: scripted transactions in, hand-computed ledger postings, trial balance and stock out, over four synthetic tenants (SAR, 3-decimal KWD, 10 percent discount, half-away rounding with a cancel). A pure-Decimal reference ledger stands in for the engine; seven seeded faults are all caught. Flipped BPL-028 to done (its spec is on main from PR 53) and QA-018 to doing. Tier 1 (test code and fixtures only, no posting logic shipped). Not run against the real engine: no engine adapter exists yet.

## Files touched
- evals/harness/tenant_acceptance.py, evals/sets/tenant_acceptance/tenants.json, evals/tests/test_tenant_acceptance.py: new
- docs/PLAN.md: BPL-028 done, QA-018 doing

## Decisions
- None, or link to ADR / strategy decision.

## Tokens or cost
Unknown or approximate, if known.

## Next step
QA-018 stays doing until an engine adapter implements `submit` and `snapshot` (ERP-021/ERP-022 lane, partner), then run the same tenants against the bench. Wiring into evals/gate/suites.py needs its own row.
