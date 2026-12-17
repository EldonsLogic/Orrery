# Session log: plt-011-budget-slice-2

Date: 2026-12-17
Author: partner
Tool and model: claude-code / opus-5.5 (reasoning effort setting 10)
Plan IDs: PLT-011

## Summary
PLT-011 slice 2: the items from the slice 1 "Left for later" list that need no founder answer. These are `caller_mismatch`, the UTF-8 byte input bound, the output limit lowered to what the budget affords (MG-006), per-attempt holds on a fallback chain, and spend recorded directly through `GatewayMeter.record_call` reaching the meter's budget store. Built by an implementation sub-agent (Opus 5.5) in the worktree for branch `plt-011-gateway-budget-slice-2`, based on `origin/main` d670a6b1. The coordinator commits, pushes and opens the PR. PLT-011 stays `doing`: the durable regional store is still a founder decision (slice 1 open question 1).

## Scope check before coding
- All four items are in the slice 1 log's "Left for later" list. The other half of item 2, charging a timeout after send, was already done in slice 1 fix round 1 (H1). What was left was per-attempt holds across a fallback chain, which did not exist.
- `docs/open-questions.md` on main: no open question blocks items 1, 2 or 4.
- Item 3 is built only in part. The refusal is built. The contract and design also say a `caller_mismatch` is written durably to the spool before the refusal returns, and that is not built. The spool (`services/gateway/spool/`) was outside this task, and its shape for model-call security rows is open (Q-886).
- Slice 1 behaviours waiting on founders (questions 2, 3 and 5) are unchanged: the platform cap is per region; a late reply is refused as `model_unavailable`/`chain_exhausted`; a missing region store gives `meter_unavailable`.

## What was built
- **`caller_mismatch` (contract section 1 rule 2).** `ModelCallRequest` gains an optional body `caller`, and `GatewayContext` gains optional `token_id` and `thread_id`. Neither new context field is written into the usage event. The body is only compared with the verified context:
  - any difference, or an id on one side only, is refused `invalid_request`/`caller_mismatch`;
  - `token_id` is required for a user actor and forbidden for any other kind;
  - `role_ids` are compared without regard to order;
  - `correlation_id` is taken, not compared;
  - unknown keys or wrong types are `schema`.
  A body `agent_id` beside a run token must match the token. With no run token (the Operate port today) it stays the event-only fallback. The check runs before the budget layers and the reservation. The refusal carries no caller text.
- **Byte input bound (contract 6.1).** The input hold is the larger of the caller estimate and the UTF-8 bytes of the canonical payload, plus a framing allowance per block and per tool:
  - canonical form: sorted keys, non-ASCII as UTF-8, dataclasses through `asdict`;
  - allowance: `input_framing_tokens` × max(1, blocks + tools);
  - refused `invalid_request`/`schema` before reserving: over 1 MiB, a lone surrogate, nesting too deep to serialize, unserializable values, mixed key types.
  No allowance value is chosen here. A regional router must be given one, like the slice 1 TTL. A default router applies the bound only once one is set.
- **Output limit (contract 2, 6.2).** `max_output_tokens` (1 to 32000) and `min_output_tokens` (default = max; above max is `limit`) are new optional fields. When min < max, the limit drops to the largest value the tenant's own layers afford. It is found by binary search over `compute_call_cost`, and the transport receives the lowered limit. Below min, the call is refused `budget_refused`/`exceeded` with nothing held.
  - New port method `BudgetStore.headroom`. It is computed as `reserve` computes, from a factored-out `_current_locked`. A race between the headroom read and the reservation can only refuse.
  - The shared platform layer never sets the limit. It still refuses in the reservation (zeroed figures, as slice 1 L2). Reason: a limit set by the platform's headroom would tell a caller about other tenants' spend.
  - Without `max_output_tokens`, the caller's output estimate stays a fixed limit (PLT-025 callers).
- **Fallback chain with per-attempt holds (contract 6.5, 7).** A route may be a chain of up to 3 attempts. Construction refuses an empty chain or a weaker-tier entry, and `code` routes only to `code`. `route_for` returns the head of the chain.
  - Each attempt reserves at its own entry's price.
  - `ProviderNotReached` releases the hold and falls back.
  - Any other transport error charges the hold, meters it once and falls back.
  - An unusable reply or a late reply ends the call, as before.
  - After a charged attempt, every later refusal reports `reservation_released: false`. That covers `budget_refused`, the latch and `chain_exhausted`.
  - `ModelCallResult` gains `attempts` and `fallback_used`.
  - Every chain entry is priced before anything is reserved, so an unpriced fallback entry cannot surface after a charged attempt and hide the charge (advisor call 2).
  - Not built: region-policy checks on chain entries (PLT-010 adds them), the routing table and the circuit breaker.
- **Direct `record_call` spend reaches the store.**
  - With `enforce_budget`, the spend is first held on every layer of the meter's store; over a cap it is refused and nothing is recorded. It is committed after the ledger write.
  - Without `enforce_budget`, it is charged unreserved.
  - A store write that fails after the event latches the store (`meter_unavailable`).
  - The router passes the new `charge_store=False`, so its calls count once.
  - An operator settling an `UnsettledCharge` of stage `meter` writes the event with `charge_store=False` (docstrings updated), so the store is not charged twice.
  - Limit: this reaches the meter's own in-process store only, not a regional router's store.

## Tests first
`services/gateway/tests/test_plt_011_slice2.py` (31 tests now) was written before the code and run against unchanged code. Result: 23 tests, 1 failure and 41 errors counting subtests; every test failed. Most failed at construction (`TypeError` on the new router keyword), not on behaviour, which is weak evidence of "failing first".

Two kinds of test were run against the finished code instead:
- The item 4 tests were added before item 4's code and failed on behaviour (`KeyError: 'ag_1'`; `BudgetRefusedError not raised`).
- Three tests were added after the code to kill surviving mutations: earlier spend in the lowered limit, the platform layer never setting the limit, and a default router's framing switch. After advisor call 2, two more were added, each checked by a mutation: an unpriced fallback entry refuses before anything is charged, and settling an unsettled `meter` charge with `charge_store=False` does not charge the store again.

**Mutation check.** One guard at a time was removed in a scratch copy outside the repo, and the gateway suite was run each time. All 21 removals failed at least one test, apart from the 3 errors the unmutated copy also has, because `contracts/` is not in the copy. The guards removed:
- the caller check, field compare, roles compare, token rule and body agent id;
- the charged flag on a refusal and the chain-exhausted released flag;
- output lowering, the lowered limit sent to the transport, and headroom ignoring spend;
- fallback after not reached, the attempt cap and the weaker-tier check;
- the size cap, the byte bound used, and the framing required on a regional router;
- the router's double count, the direct enforce hold and the direct store charge;
- pricing every chain entry before the loop, and `charge_store` honoured.

## Existing tests changed on purpose
In `test_plt_011_budget_store.py`:
- `_req` sends an empty payload, so the hold stays the caller's estimate there.
- The regional helpers pass `input_framing_tokens=0`.
- Two tests expected a spoofed body `agent_id` beside a run token to be served and ignored. That is now `caller_mismatch`. One test asserts the refusal; the other sends a matching id. The arithmetic is unchanged.

## Behaviour changes for callers
- A body `agent_id` that differs from the run token's agent id is refused.
- A regional router needs `input_framing_tokens`.
- A direct `record_call` can now be refused by a store layer, for example a platform cap the PLT-025 ledger never knew.
- The Operate port (Eldon's lane) uses a default router with no allowance, so its holds are still its chars/3 estimate. With the byte bound on, `test_review_fixes.py::test_two_tenants_interleaved_meter_and_budget_on_their_own_tenant` fails (t_beta stops after 1 call, not 2). For that reason the bound is switched on by configuration. Moving Operate onto the bound needs that test changed in Eldon's lane.

## Checks run
- `REQUIRE_EVSTREAM_TESTS=1 PYTHONPATH=services:services/blueprint/events python -m unittest discover -s services/gateway/tests` (CI's command) in a temporary uv environment (`services/blueprint/requirements.txt`, `pydantic>=2`): 252 tests OK, 1 expected failure. With the system Python: OK, 5 skipped.
- Operate port tests `services/operate/tests/runtime/test_trace_gateway.py` and `test_review_fixes.py` (read-only, pytest in the same environment): 20 passed. The whole Operate suite was not run.
- `python3 -m compileall services/gateway`: OK.
- `python3 scripts/check_repo_hygiene.py`: OK.
- `python3 scripts/check_lanes.py --base origin/main --head HEAD`: OK, but it diffs committed work only and nothing is committed yet. Every changed code path is under `services/gateway/` (partner lane); the log is shared.

## Size
About 303 added and 80 removed non-test lines (`router.py` 225/73, `metering.py` 48/2, `budget_store.py` 30/5). Tests: 428 new lines, plus 12/5 in the slice 1 test file.

## Open questions for the founders
Each item below is a conflicting reading or a gap. I could not edit `docs/open-questions.md` (it was outside this task), so the coordinator should add them there. The current behaviour of each fails closed or is the narrower choice.

1. **The platform layer refuses instead of lowering the output limit.** Contract 6.2 says the limit drops to the largest affordable value. Here the limit is lowered only on the tenant's own layers, and the shared platform layer refuses, because a limit set by it would reveal other tenants' spend (the slice 1 L2 reasoning). Which reading holds?
2. **A request with no body `caller` skips the `caller_mismatch` check.** The contract makes `caller` required. On this internal envelope, PLT-025 and Operate callers send none today, so for them the check is bypassed (the body `agent_id` beside a run token is still checked).
3. **The body `correlation_id` is ignored.** The contract says it is the one `caller` field taken from the body, as the audit id. The context's value is used instead and the body's is not compared.
4. **The byte bound is off on a default router with no framing allowance.** Design 3.3 says the chars/3 caller estimate is not the bound. Turning it on everywhere needs `services/operate/tests/runtime/test_review_fixes.py::test_two_tenants_interleaved_meter_and_budget_on_their_own_tenant` changed in Eldon's lane.
5. **A `caller_mismatch` refusal leaves no security record at all yet,** neither buffered nor durable. Q-673(b) already decided it is written durably; only the spool shape is open (Q-886, PLT-028).

## Left for later
- The durable regional store (founder decision, slice 1 question 1). PLT-011 stays `doing`.
- The durable `caller_mismatch` security row on the spool (PLT-028, Q-886, Q-673(b)).
- The framing allowance value, set per routing entry at admission. Whether a byte-level tokenizer bound holds for each provider is UNVERIFIED.
- Region policy for fallback entries (PLT-010). The routing table per market, `fallback_from` logging, and the circuit breaker (PLT-009 design 3.2).
- `services/gateway/__init__.py` was outside this task's paths and was not changed. No new class needs exporting; the new constants (`MAX_REQUEST_BYTES`, `MAX_OUTPUT_TOKENS`, `MAX_ATTEMPTS`) are module-level in `router.py` only.
- The Operate port: a run-token context (slice 1 L4), the byte bound and a body `caller` (Eldon's lane).
- `record_call` spend reaches only the meter's store. A regional deployment must meter through the router.
- Windows and monthly reset, plan entitlements (PLT-021), and routing overrun alerts (PLT-032).

## Review during the session
Advisor (Opus-class reviewer, 2 calls). Call 1, before the approach: the order of work, the guards for `token_id` and `role_ids`, configuring the framing allowance rather than choosing a number, not double-counting in `record_call`, and the deadlock risk when resolving layers under the meter lock. Call 2, before done. Two code fixes, both made with a test and a mutation check: price every chain entry before the first attempt, and settle a `meter` charge with `charge_store=False`. Also: the open questions above, and the line on the absent `caller_mismatch` security record. A grep found no code that serializes the context into a stored row, so the new `token_id` reaches only `UnsettledCharge.ctx` in memory.

## Tokens or cost
Not measured.

## Next step
Coordinator: commit, push, open the PR (Tier 3 proposed) and ask for the RULES 42 security review by a different model. Then the left items above, and the slice 1 founder questions.

## Fix round 1
Round-1 RULES 42 review on PR #818 at b2c473c2 by Claude Fable 5.2 (same family, different model): CHANGES-grade, with 1 High, 4 Medium and 8 Low findings. Fixed by an implementation sub-agent (Opus 5.5) in the same worktree. Every finding is fixed in this PR (RULES 53). Paths touched: `router.py`, `metering.py` and the two PLT-011 test files. `budget_store.py` did not need a change.

**A correction to the text above.** "Open questions for the founders" says that each item there "fails closed or takes the narrower choice". Two do not, and both are fail-open on a **default** router (the one the Operate port uses):
- **A missing body `caller` is not checked**, so a user context with no `token_id` goes unnoticed too.
- **The byte bound is not used for the hold** when no framing allowance is set. The hold stays the caller's estimate, and resolved content is not counted on any router (M2 below).

A regional router now closes the first gap. The default router keeps both gaps until the Operate port sends a body `caller` and the framing allowance is set (Eldon's lane).

| Finding | Fix | Test (failing first: against b2c473c2, or by mutation) |
|---|---|---|
| H1: fallback ran on any exception | New `TransportFailure` in `router.py`, which `ProviderNotReached` now subclasses. Only `TransportFailure`, `TimeoutError` or `ConnectionError` falls back. Any other exception charges the hold once, meters it once, and ends the call `model_unavailable`/`chain_exhausted`, released `false`. The call is never re-sent. With no hold (a `code` call) the exception is raised again, as before. | `test_only_a_transport_failure_falls_back`: on b2c473c2 with only a stub `TransportFailure` class added, the ValueError, provider-refusal and RuntimeError subtests failed (`ModelCallRefused not raised`: the call fell back to the next entry and was served). |
| M1: fail-open defaults described as fail closed | The wording is corrected here and in PR body v2. A regional router now refuses a missing body `caller` (`schema`). Every router checks the 1 MiB limit and lone surrogates; this was small and broke no Operate test. A default router without an allowance validates leniently (values JSON cannot hold are written with `str`, as the Operate port's own estimate does) and keeps the caller's estimate as the hold. | `test_a_regional_router_requires_the_body_caller` and `test_a_default_router_refuses_oversized_or_surrogate_input`: both failed on b2c473c2. `test_a_default_router_still_serves_values_json_cannot_hold`. |
| M2: the bound covers `payload` only | Documented in the `_input_bound` docstring and under "What is left". Content resolved from `prompt_version` or by reference, data wrappers and resolved tool specs are not counted. Framing is counted per item of a top-level `blocks`/`tools` list only; any other shape gets one allowance. The gateway does not assemble the prompt yet, so no shape is guessed. | Documentation only. |
| M3: `record_call(enforce_budget=False)` could drop the event | Without `enforce_budget` the event is always written. A store problem (a store already latched, or a failed store write) latches it with an `UnsettledCharge("commit")`, and nothing is raised. A configuration gap (`policy_missing`, `layer_unbound`) is logged as a warning (tenant id and reason only) and the spend stays off the store's layers. This is fail-open for the store, chosen because a latch would refuse every tenant on a shared store over one tenant's configuration (the slice 1 `HoldNotFound` precedent). With `enforce_budget`, behaviour is unchanged. Only `services/gateway/__main__.py` calls it this way. | `test_unenforced_spend_on_a_latched_store_is_still_metered` and `test_unenforced_spend_with_an_unresolvable_layer_is_still_metered`: both errored on b2c473c2. |
| M4(a): release of the store hold when the meter's check refuses | The code was right; a test is added. | `test_the_store_hold_is_released_when_the_meter_check_refuses`: the mutation is killed. |
| M4(b): the latch check in `record_call` | Test added. | `test_unenforced_spend_on_a_latched_store_is_still_metered` (first half): the mutation is killed. |
| M4(c): a failed store write latches | Test added for both modes. | `test_a_failed_store_write_latches_the_store`: the mutation is killed (and the `enforce=False` subtest failed on b2c473c2). |
| M4(d), and the `_finish` template (`router.py:453` at b2c473c2) | Tests added. | `test_a_charged_timeout_is_metered_at_the_lowered_limit` and `test_an_unusable_reply_is_metered_at_the_lowered_limit` (310 tokens, 410 micro-USD, equal to the store commit): both mutations are killed. |
| L1: body `agent_id` against `caller.agent_id` | Test added. | `test_the_body_agent_id_must_match_the_body_caller`: the mutation is killed. |
| L2: `code` skips the bound | Test added. | `test_a_code_call_is_not_bounded_by_its_payload`: the mutation is killed. |
| L3: attempts share `call_id` | Documented, not changed. Every attempt's event has its own `event_id`; an attempt number lands with `fallback_from` logging. | `test_attempts_share_the_call_id_and_have_their_own_event_ids`. |
| L4: an unpriced entry raised a raw `KeyError` per call | Every chain entry is priced in `__init__`; an unpriced one raises `ValueError` there. Each call still prices again. | `test_an_unpriced_fallback_entry_refuses_before_anything_is_charged` (changed on purpose): failed on b2c473c2. |
| L5: a chain over 3 was cut silently | Refused in `__init__`. | `test_the_chain_is_at_most_three_attempts` (changed on purpose): failed on b2c473c2. |
| L6: the whole body was serialized before the 1 MiB check | A `str` or `bytes` over the limit in characters is refused before it is encoded. A structure is encoded piece by piece (`JSONEncoder.iterencode`, same settings) and stops at the limit. | `test_the_size_check_stops_at_the_limit`: the mutation (no early stop) is killed. On b2c473c2 it failed only because a default router had no check at all. The existing canonical-bytes test still passes. Cost (local, one run): about 0.2 ms for a typical 8 KB payload (0.07 ms with one-shot `json.dumps`), and about 4.4 ms near 1 MiB (4.9 ms one-shot). The usual case is slower, and the oversize case is bounded. |
| L7: a failed release was swallowed | Logged as a warning (`gateway.router`, tenant and hold id only). It still fails closed: the hold counts until its TTL, or, on a default router, until an operator releases it. It is not latched, because one failed release would refuse every tenant. | `test_a_failed_release_is_logged`: failed on b2c473c2. |
| L8: a user context without `token_id` | The contract makes `token_id` required for a user and forbidden for any other kind. `GatewayContext` now refuses a `token_id` on a non-user actor. A user without one is refused on a regional router through the required `caller`. A default router still accepts one (fail-open), because `services/operate/runtime/gateway_port.py` builds exactly that context (Eldon's lane). | `test_token_id_is_required_for_a_user_and_forbidden_otherwise` (changed on purpose: it failed on b2c473c2) and `test_a_user_context_without_a_token_id_is_refused_on_a_regional_router`. |

**Existing tests changed on purpose.**
- Both test files now build regional routers through `_AutoCallerRouter`, a test helper that sends the body `caller` matching the context when a test sends none. The caller rules themselves are tested on the plain router.
- `test_bad_fields_are_refused_before_anything_is_reserved_or_sent`: an empty body `agent_id` is now `caller_mismatch`, not `schema`, because the caller is compared first.
- `test_the_body_agent_id_must_match_the_run_token`: the event-only fallback case now runs on a default router, the Operate case.
- The 4-entry chain test, the unpriced-entry test and the `token_id` test are described in the table.

**Mutation check.** 20 mutations were applied one at a time in a scratch copy outside the repo, and both PLT-011 test files were run each time. All 20 were killed: M4(a) to (d), the `_finish` template, L1, L2, H1, the required caller, validation on the default router, strict mode on a regional router, M3 (the latched store, plus three for the configuration gap: latching, the warning, and raising), and L4 to L8.

**Correction to "Left for later" above.** That section says no new class needs exporting. That is no longer true: `TransportFailure` (`router.py`) should be added to `services/gateway/__init__.py` and `__all__`, and that file is outside this task. Until then, a PLT-009 transport imports it from `gateway.router`.

**Checks.**
- CI command in the uv environment: 268 tests OK, 1 expected failure.
- Operate `test_trace_gateway.py` and `test_review_fixes.py` (pytest, read-only): 20 passed. These are the only Operate tests that import the gateway, checked with a grep over all `.py` files including `conftest.py`.
- `compileall services/gateway`: OK.
- `check_repo_hygiene.py`: OK.

**Size.** Against d670a6b1, about 380 added and 80 removed non-test lines.

**Founder question 5** (Fable: it needs an entry before merge). This task could not edit `docs/open-questions.md`. The exact entry text is in the coordinator's result file for the coordinator to add.

**Review during the fix.** Advisor (Opus-class), 2 calls: one before the approach, one before done.

## Fix round 2
The last round on PR #818. It answers Eldon's delta line-by-line at fdb7b0a9 (5 items, Option B), the Opus and Sonnet reviews for Eldon, and the one open Low from the Fable round-2 fix-check. Implementation sub-agent: Opus 5.5, with 2 advisor calls (Opus-class): one before the approach, one before done. Paths touched: `router.py`, `metering.py`, `__init__.py`, `test_plt_011_slice2.py` and `docs/open-questions.md`. `budget_store.py` and the slice 1 test file did not need a change.

| Item | Fix | Test (failing first: against fdb7b0a9, or by mutation) |
|---|---|---|
| Metering, unenforced spend with a missing layer (`metering.py` `record_call`) | A new private `_resolve_layers` returns every layer that resolves plus each missing one as (kind, reason). `budget_layers` refuses on the first missing one, as before. Without `enforce_budget`, `record_call` charges every resolvable layer (platform and tenant included) and logs one warning per missing layer, with the tenant id, layer kind and reason only. The missing layer stays off the shared store and nothing is latched (accepted by Eldon). | `test_unenforced_spend_charges_every_layer_that_resolves`: failed at fdb7b0a9 (platform and tenant headroom unchanged, log without the layer). It also checks that a `token_id` sentinel never reaches the log and that `enforce_budget` still refuses. The mutation "drop every layer when one is missing" is killed. |
| Nesting depth (`router.py` `_input_bound`) | New `MAX_NESTING_DEPTH = 100` (JSON containers; a bare list is depth 1). An iterative walk (`_check_shape`) refuses a deeper body, a cycle included, before encoding. It descends only into dict, list and tuple, like the encoder, and never calls `str`. It stops as too large once the values it has seen or queued pass `MAX_REQUEST_BYTES` (each JSON value is at least one byte), so its own memory is bounded. This applies to every router, so the default router (Operate) now refuses a payload nested deeper than 100. | The over-cap cases in `test_unmeasurable_or_oversized_input_is_refused_before_reserving` failed at fdb7b0a9. `test_a_payload_nested_exactly_to_the_cap_is_measured` pins the boundary. Mutations killed: cap check removed, off by one, walk not called. |
| Str/bytes length pre-check (`router.py`, the `len(body) > MAX_REQUEST_BYTES` line) | No code change. | `test_an_oversized_str_is_refused_before_it_is_encoded` (a `str` subclass that records `encode`, on a regional and a default router). It passes at fdb7b0a9, where the check exists. With the check removed it fails: `1 failed, 52 passed`. A bytes case cannot kill this mutation, because bytes are never encoded. |
| Tests (`test_unmeasurable_or_oversized_input_is_refused_before_reserving`) | The 100,000-deep list is replaced by one at `MAX_NESTING_DEPTH + 1`, plus the same inside a dict, a self-referencing dict, and `bytes` of 1 MiB + 1. | As above. |
| Open questions | Founder questions 1 to 4 added as Q-904 to Q-907 next to Q-903. Q-905 and Q-907 are marked fail-open on a default router. Q-904 to Q-907 were free on main and on every fetched branch. | Docs only. |
| `TransportFailure` export and adapter rule | Exported from `services/gateway/__init__.py` and `__all__`. The `TransportFailure` docstring states the mapping rule. An adapter maps its library's classes and provider status codes: `ProviderNotReached` when nothing was written (for example `ConnectionRefusedError` on connect, or a 429 or overload before acceptance); `TransportFailure` for a timeout or connection loss after a possible send, a 5xx, or a 429 or overload after acceptance; anything else is neither. An unmapped built-in `ConnectionError` or `TimeoutError` subclass, a raw `ConnectionRefusedError` included, still falls back but is charged, never released. httpx 0.29.0 `ReadTimeout` and `ConnectError` derive from `httpx.TransportError`, not the built-ins (checked locally 2026-12-18), so an httpx adapter must map them. | `test_transport_failure_is_exported_for_adapters` failed at fdb7b0a9. The fallback test now imports the class from the package. `test_a_non_transport_failure_ends_chain_exhausted_without_a_retry` (TypeError, PermissionError) pins `model_unavailable`/`chain_exhausted`, released `false`, one dispatch, one event, no retryable flag. It passes at fdb7b0a9, as a pinning test should. |
| Fable r2 Low: a `__str__` that raises on a default router | The `_input_bound` call has its own `except Exception` that maps to `schema`. The outer `except` stays narrow, so errors from the caller check are not swallowed. | `test_a_payload_whose_str_raises_is_refused_on_a_default_router` failed at fdb7b0a9 (raw `RuntimeError`). The mutation "narrow except back" is killed. |

**Note on the contract.** The contract's refusal table lists `model_unavailable`/`chain_exhausted` as retryable. The router sets no retryable flag on `ModelCallRefused`, and this round does not touch contract files. Whether a non-transport failure should be returned as retryable is for whoever maps the exception to the wire refusal.

**Not pinned by a test.** The walk's node-count stop (`seen + queued > MAX_REQUEST_BYTES`) guards memory only; the encoder's 1 MiB check gives the same answer without it.

**Checks.**
- In a uv env (Python 3.12, pytest, jsonschema, pydantic 2): `test_plt_011_slice2.py` and `test_plt_011_budget_store.py` gave 97 passed, 64 subtests passed.
- CI command (`REQUIRE_EVSTREAM_TESTS=1 python -m unittest discover -s services/gateway/tests`): 274 tests OK, 1 expected failure.
- Operate `test_trace_gateway.py` and `test_review_fixes.py` (read-only): 20 passed.
- `compileall services/gateway`: OK.
- `check_repo_hygiene.py`: OK.
- Failing-first runs: the new test file was run against a `git archive` of fdb7b0a9, with only a stub constant and the export added so it would import: 7 failed, as listed above. The 6 mutations were run in a scratch copy outside the repo; all were killed.
