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

## Fix round 1
RULES 42 security review, round 1 (Claude Fable 5.2, review 6374759261 on head 3b630f65): FAIL, 0 Blocker, 2 High, 6 Medium, 5 Low. Fixed in this PR (RULES 53) by an implementation sub-agent (Opus 5.5, effort high) in the same worktree. Paths changed: `services/gateway/` and this log only. No `contracts/`, `services/operate/` or plan file was edited.

| Finding | Fixed | Where | Test |
|---|---|---|---|
| H1: a timeout after send released the hold | yes | `router.py:50` adds `ProviderNotReached`; only that error releases (`router.py:281`). Any other error charges the hold, meters once and refuses `model_unavailable` with `reservation_released: false`; a non-`Exception` interrupt is charged and re-raised, still as the interrupt if the charge itself fails (`router.py:289`) | `test_timeout_after_send_charges_the_hold_and_meters_once` (the reviewer's 20-timeout probe: 1 dispatch, 1 event, 19 refused), `test_a_connection_error_is_not_proof_nothing_was_sent`, `test_an_interrupt_during_the_call_is_charged_and_re_raised`, `test_transport_error_releases_the_hold` |
| H2: bad fields caught only after dispatch | yes | `router.py:234-235`: `call_id` and a usage template built from the request (`purpose`, `prompt_version`, `tool`, `audit_id`, body `agent_id`, route model and tier) are checked before the reservation; refused `invalid_request`/`schema`, released. Every charge after dispatch meters this template, so recovery cannot fail on a bad field | `test_bad_fields_are_refused_before_anything_is_reserved_or_sent` |
| M1: zero estimates bypass the cap | yes | `router.py:261`: a non-`code` call with a zero input or output estimate is refused (`invalid_request`/`schema`, released) when any budget layer applies. With no layer at all there is no cap to bypass, so PLT-025 callers without budgets are unchanged | `test_zero_estimates_are_refused_when_a_budget_layer_applies`; `test_gateway_metering.py` `test_router_precheck_blocks_transport_and_commits_actual_spend` changed on purpose (below) |
| M2: failed commit latched one router, lost the cost | yes | `budget_store.py:342-389`: `UnsettledCharge` (stage, tenant, hold id, cost, tokens, call id, context, usage) and a process-wide `StoreFailureLatch` keyed by store; the router checks it before reserving (`router.py:267`). `clear_store_failure` now returns the unsettled charges; `unsettled_charges` reads them | `test_failed_commit_withholds_content_and_refuses_later_calls` (two routers, one store) |
| M3: missing policies did not refuse | yes | `router.py:131-136`: a regional router needs the platform and tenant layers required. `metering.py:479-553`: a tenant with any grant or run policy has that layer configured, so a missing id is `layer_unbound` and an id with no policy is `policy_missing` (both setters are new in this PR, no existing caller). Session caps stay opt-in per session as in PLT-025, unless a deployment puts `session` in `required_layers` | `test_regional_tenant_without_a_policy_is_refused`, `test_grant_and_run_caps_refuse_a_context_without_the_id`, `test_regional_store_needs_a_ttl_that_covers_the_attempt_timeout` |
| M4: session layer id from the body's `correlation_id` | yes | `metering.py:548`: the session layer uses `ctx.session_id` only; a call with no verified session gets no session layer. `record_call` and `precheck_budget` still key their PLT-025 session ledgers by `effective_session_id`; that is bookkeeping, not a budget layer, and was left | `test_session_layer_uses_the_verified_session_only` |
| M5: events and alerts lost after the commit | yes | `router.py:160-196`: one `_settle` path commits, delivers alerts, then meters. A failed meter write latches the store with an unsettled `meter` charge and refuses `meter_unavailable`, released false. `_deliver` never raises: alerts with no sink or a failing sink go to `undelivered_alerts()`. The unusable-reply and timeout paths deliver alerts too. A regional router needs an `alert_sink` (`router.py:133`) | `test_a_failed_meter_write_latches_the_store_and_keeps_the_charge`, `test_alerts_are_never_lost_and_never_turn_a_paid_reply_into_an_error`, `test_an_unusable_late_reply_still_sends_its_overrun_alert` |
| M6: tests survived removing guards | yes | New tests at `tests/test_plt_011_budget_store.py:417-686`; the lock test uses a policy whose cap read sleeps, so an unlocked check-then-hold interleaves | Mutation run below |
| L1: finished holds scanned on every call | yes | `budget_store.py:201,235,261,276`: TTL expiries in a heap; committed holds and holds released by `release` are dropped; only holds released by the sweep stay, for a late commit | `test_finished_holds_are_dropped_and_swept_holds_kept_for_a_late_commit` |
| L2: platform refusal showed other tenants' totals | yes | `budget_store.py:187`: a platform-scope refusal carries 0 for limit, current and projected | `test_a_platform_refusal_carries_no_platform_totals` |
| L3: tokens of a zero-estimate `code` call not counted | yes | `budget_store.py:205` `charge_unreserved` (new port method); `router.py:328` charges reported usage of such a call after the reply. `code` calls stay available | `test_a_code_call_that_reports_usage_counts_toward_the_caps` |
| L4: event `agent_id` falls back to the body | partly | `router.py:202`: with a run token in the context (agent or run id) only the token's agent id is used. With no run token the body value is still the event-only fallback: the Operate port sends its agent id only in the body, and its context builder (Eldon's lane) does not carry run-token ids yet. Dropping the fallback here would strip `agent_id` from Operate's meter events | `test_the_event_agent_id_comes_from_the_run_token_when_there_is_one` |
| L5: TTL floor skipped without the attempt timeout | yes | `router.py:131`: a regional router needs `max_attempt_timeout_s` | `test_regional_store_needs_a_ttl_that_covers_the_attempt_timeout` |

**Changed on purpose for PLT-025 callers.** `test_gateway_metering.py` `test_router_precheck_blocks_transport_and_commits_actual_spend` used to send a zero-estimate call under a cap and assert the ledger went to 960k against a 500k cap, the overshoot contract section 6 forbids. It now asserts the zero-estimate call is refused before dispatch and an estimate that does not fit is refused by the hold (ledger stays 480k, 1 dispatch). Transport errors now end as a `ModelCallRefused` instead of the raw transport exception. The Operate port is unaffected: it always sends non-zero estimates.

**Mutation check (M6).** A temporary copy of `services/gateway` outside the repo, one guard removed at a time, the gateway suite run each time: every one of 20 removals failed at least one test (store lock in reserve, session layer, run layer, sweep inside reserve, `platform_over_cap` once, H1 release on any error, H2 call-id and usage checks, M1, M2 latch check, M3 configured layers and regional required layers, M4 correlation fallback, M5 meter latch and alert queue, L1, L2, L3, L4, L5). In the copy `test_plt_043_redact_check` also errors at import because it reads `services/operate/runtime/redact.py`; that happens unmutated too.

**Checks run.**
- `REQUIRE_EVSTREAM_TESTS=1 PYTHONPATH=services:services/blueprint/events python3 -m unittest discover -s services/gateway/tests` (CI's command) in a temporary uv environment with `services/blueprint/requirements.txt` and `pydantic>=2`: 140 tests OK, 1 expected failure. The same with the system Python fails 6 tests only because `jsonschema` is not installed here.
- `python3 -m unittest discover -s services/gateway/tests -t .`: 140 tests OK (5 skipped, 1 expected failure).
- Operate port tests `services/operate/tests/runtime/test_trace_gateway.py` and `test_review_fixes.py` with pytest in the same temporary environment: 20 passed. The whole Operate suite was not re-run.
- `python3 -m compileall services/gateway`: OK. `python3 scripts/check_repo_hygiene.py`: OK.

**Size.** Fix round 1: about 280 added and 80 removed non-test lines in `services/gateway/`. The PR against its merge base is now about 800 added non-test lines and 700 test lines, above the 400 aim.

**Left open, with reasons.**
- The byte input bound (MG-006) is still later work; M1 only refuses zero estimates.
- The failure latch is in-process: a durable store must keep it itself so other processes see it. The store technology is a founder decision (open question 1).
- Holds released by the TTL sweep are kept until a late commit arrives; pruning them needs a retention value, which is not chosen here.
- Alerts that no sink took are kept in memory on the router (`undelivered_alerts`) without a bound, as `LocalBudgetStore.alerts` already is; every router without an `alert_sink` (all PLT-025 and Operate routers today) grows it by one per overrun. Routing them to the security stream is PLT-032.
- Behaviour change for callers: a tenant with any grant or run cap now needs that id in the context and a policy for it.
- L4 as above: the full fix needs the Operate context builder to carry the run-token agent id (Eldon's lane).

Advisor: 2 calls in this round (before the approach, before done).

**Eldon's review at 3b630f65 (four items).**
- **Item 1 (fixed).** A hold the TTL sweep released can now be committed once only; a second commit is refused instead of counted again.
- **Item 2 (fixed).** The router no longer catches `BaseException`. Only the typed "provider not reached" error releases a hold; any other error charges the hold and meters once. An interrupt now passes through, and its hold ends at the TTL. This replaces the H1 sentence above that an interrupt is charged. The interrupt test was rewritten on purpose because the review asked for it, and the release test was renamed to match.
- **Item 3 (deferred).** A policy-less default router stays uncapped for now. Making the tenant layer required by default breaks 3 Operate tests in Eldon's lane (named in the PR body). Regional routers already refuse, and `__main__.py` only sums logs offline.
- **Item 4 (fixed).**
  - `commit` and `release` check the tenant.
  - Hold ids are random.
  - Holds released by the sweep are pruned after an hour or past 10,000. This closes the "no retention value" note above.
  - A late reply whose hold was pruned is charged without blocking other tenants.

Checks: CI command 146 OK; Operate port tests 20 passed; each new guard removed in a scratch copy fails a test.
