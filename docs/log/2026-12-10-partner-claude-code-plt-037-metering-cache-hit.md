# Session log: plt-037-metering-cache-hit

Date: 2026-12-10
Author: partner
Tool and model: claude-code, Claude Sonnet 5.5, advisor Opus 5.5 (implementation sub-agent, wave 88)
Plan IDs: PLT-037

## Summary
The gateway usage event now marks answers served from the response cache (`data.cache_hit: true`, zero usage), as model-call contract section 8 expects (follow-up from the #368 re-review). The field is absent on every other event. A cache hit that claims token usage or a cost is refused. `trace` already held only the four Contract 4 fields; a test now keeps it that way. No rates or billing amounts changed, and nothing under `contracts/` was edited.

## Files touched
- services/gateway/metering.py: `CallUsage.cache_hit` (default false) with the zero-usage check; `build_ai_usage_event` emits `data.cache_hit` and refuses a non-zero cost on a hit.
- services/gateway/tests/test_plt_037_usage_events.py: new, 7 tests (cache hit, normal call, trace filtering, refusals), each emitted event checked with `evstream.validate_event`.
- services/gateway/tests/test_gateway_metering.py: a module hook runs `evstream.validate_event` on every event the existing metering tests emit.
- services/gateway/tests/test_sec_004_gateway_isolation.py: validates the two events the isolation test emits (found by the advisor check).

## Tests
- `REQUIRE_EVSTREAM_TESTS=1 PYTHONPATH=services:services/blueprint/events python3 -m unittest discover -s services/gateway/tests`: 78 tests, OK, 1 expected failure (71 before the change, plus 7 new).
- One-off check across the whole gateway suite before the last test edit: 21 events built through the meter, 0 invalid.

## Decisions
- None.

## Tokens or cost
Not measured.

## Next step
- Nothing left for PLT-037; the coordinator commits, opens the PR and flips the row.
- For whoever builds the gateway response cache: `GatewayMeter.record_call` enforces budgets by default, so for a tenant already above a cap a cache hit raises `BudgetExceededError` and is not metered. The contract says a hit has no reservation but is still metered; the caller must either refuse before serving the cached answer or record it with `enforce_budget=False`. Not changed here (budget behaviour is outside this row).
