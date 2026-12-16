# Session log: plt-011-budget-store

Date: 2026-12-16
Author: partner
Tool and model: claude-code / opus-5.5
Plan IDs: PLT-011

## Summary
PLT-011 slice 1: the budget store port (reserve, commit, release, TTL sweep), a local in-process store, the reserve/commit/release step in the gateway router in place of `precheck_budget`, per-agent and per-grant attribution taken from the verified context, and a per-region store selection that fails closed. Built by an implementation sub-agent (Opus 5.5, effort high) in the worktree for branch `plt-011-tenant-budget-store`, based on `origin/main` 64f7211d. The coordinator commits, pushes and opens the PR.

## Founder decision
The partner, 2026-12-16, on the card "build PLT-011 against ADR-0053 (model gateway design, still Proposed) now": "11. A". ADR-0053 is still **Proposed**; this slice follows its decision 4, design section 3.3 and contracts/model-call.md section 6 as written.

## PLT-009 port folded in
On main, PLT-009 is marked done, but the gateway had no `BudgetStore` port: `MeteredGatewayRouter.execute` still called `precheck_budget` and then committed with `enforce_budget=False`, which design section 8 says the port replaces. PLT-009 and PLT-011 are both partner rows, so the missing port is built here (RULES 53). The `BudgetStore` names under `services/operate/channels/` are Eldon's messaging-channel work, a different thing, and were not read as the port or touched.

## What was built
- `services/gateway/budget_store.py` (new): `BudgetStore` port; `LocalBudgetStore` (one lock; all layers are checked before any is held; each hold ends once; TTL sweep; overrun recorded per tenant, so on the platform layer tenant X is judged on total spend minus every other tenant's overrun; `overrun` and a single `platform_over_cap` alert; committed and held spend per agent and per grant); `RegionalBudgetStores` (tenant to region to store, fails closed on an unknown region, a region with no store or a lookup error); `SingleBudgetStore` (the router's default selector). `commit` sweeps expired holds first, so a reply past its TTL is late whether or not a sweeper ran.
- `services/gateway/metering.py`: `BudgetRefusedError` (contract `budget_refused` with its four closed reasons; subclass of `BudgetExceededError`, so the Operate gateway port's existing catch still fails closed); `BudgetLayer`, `LAYER_KINDS`; `GatewayContext` gains optional `agent_id`, `run_id`, `grant_id`, `grant_version` (from the signed run token only); `GatewayMeter` owns one `LocalBudgetStore` (so every router on one meter shares one set of caps) and gains platform, grant and run budgets, `required_layers` and `budget_layers(ctx)` (`layer_unbound` and `policy_missing` only for layers configured as required, so existing callers with no budgets keep working).
- `services/gateway/router.py`: reserve on every layer before dispatch, release on a transport error, commit the actual cost after; store unreachable or no regional store gives `budget_refused`/`meter_unavailable` with no dispatch; a failed commit withholds the content, emits no usage event and refuses later calls on that store until an operator clears it; a reply after a TTL release is committed as an overrun with one `meter.ai_usage` event and an alert, and its content is discarded; a provider response that cannot be metered after dispatch is charged at the hold, metered once and refused (`model_unavailable`, `reservation_released: false`); a regional store needs `hold_ttl_s`, checked against 3 x the largest attempt timeout plus the margin when those are given (no value is chosen here). `precheck_budget` stays on the meter for direct callers; the router no longer calls it.
- `services/gateway/tests/test_plt_011_budget_store.py` (new): 19 tests covering all-or-none, routers sharing one meter's caps, a commit past TTL with no sweeper, an unusable response after dispatch, concurrent reservations (threads), TTL release, hold ends once, overrun refusing only over-cap layers, platform overrun per tenant, tenant-keyed layers, store unreachable, failed commit, missing region store, TTL floor, late reply, attribution per agent and grant, grant layer binding and caps, transport error release.

## Checks run
- `PYTHONPATH=services:services/blueprint/events python3 -m unittest discover -s services/gateway/tests` (CI's command): 122 tests OK (5 skipped, 1 expected failure); was 102 before. Every existing test passes unchanged.
- `python3 -m pytest services/gateway/tests -q` through a temporary uv environment (pytest is not installed system-wide): 121 passed, 1 xfailed.
- Whole Operate suite (CI runs it on any gateway change; only `test_trace_gateway.py` and `test_review_fixes.py` import the gateway), read-only: 2441 passed, 1 skipped.
- `python3 scripts/check_repo_hygiene.py`: OK. `scripts/check_lanes.py` diffs committed work only; the same lane lookup on the changed paths: all `services/gateway/` paths are partner lane, the log is unassigned.

## Left for later slices
- The UTF-8 byte input bound and the output limit that drops to what the budget affords, never below `min_output_tokens` (MG-006); reservations here still use the caller's estimate fields.
- Per-attempt holds on fallback and charging a timeout after send (the PLT-009 routing chain); slice 1 releases the hold on any transport error.
- `caller_mismatch` between the body and the principal. The event's `agent_id` prefers the verified context but still falls back to the request body when the context has none (keeps PLT-025 and the Operate port working); it is never used as a budget layer or attribution id.
- Spend recorded directly through `GatewayMeter.record_call` (not through the router) is not seen by the budget store.
- Budget windows and monthly reset, plan entitlements on the tenant layer (PLT-021).
- The durable regional store itself (see open questions), routing overrun alerts to the platform security stream (PLT-032), building `GatewayContext` agent, run and grant ids from the signed run token at the caller.
- Size: about 620 changed non-test lines (port, store, router, exports and docstrings; `git diff --stat` 298+/26- on tracked files plus the new 299-line `budget_store.py`), above the 400 aim; the cut is coherent.

## Open questions for the founders
1. Which durable store technology holds the regional budget counters? The design names none, so only the port, the local store and the fail-closed regional selection are built.
2. The platform cap across regions: each regional store keeps its own platform counter, so in slice 1 the platform cap holds per region, not globally.
3. A reply that arrives after its hold was released, in the synchronous router: refused as `model_unavailable`/`chain_exhausted` with `reservation_released: false` (treated as a timed-out attempt). Confirm.
4. Per-grant attribution lives in the store only: Contract 4 closes the `meter.ai_usage` event, so the grant id cannot go in it without a contract change (Eldon's lane). Nothing was added to `contracts/`.
5. A tenant whose region has no store is refused with `budget_refused`/`meter_unavailable` (not `policy_missing`). Confirm.

ADR-0053 open questions Q-883 to Q-887 stay open: no consent check and no audit spool change here.

## Review during the session
Advisor (2 calls): before the approach, and before done. The second found three defects, fixed here with tests: caps were per router instead of per meter; a commit did not sweep expired holds first; an error after dispatch could leave the hold open and drop the spend.

## Tokens or cost
Not measured.

## Next step
Coordinator: commit, push, open the PR (Tier 3 proposed), and ask for the RULES 42 security review by a different model; then the open questions above.
