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
