"""PLT-011 slice 2: caller_mismatch, the UTF-8 byte input bound and the budget-lowered output limit (MG-006), and
per-attempt holds on a fallback chain.

Contract: contracts/model-call.md section 1 rule 2, section 2, section 6.1, 6.2, 6.3, 6.5 and section 7; design:
docs/architecture/model-gateway.md sections 3.2 and 3.3.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import unittest

GATEWAY_PARENT = Path(__file__).resolve().parents[2]
if str(GATEWAY_PARENT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_PARENT))

from gateway import (  # noqa: E402
    BudgetPolicy,
    BudgetRefusedError,
    DEFAULT_ASSUMED_RATES,
    GatewayContext,
    GatewayMeter,
    LocalBudgetStore,
    MeteredGatewayRouter,
    ModelCallRefused,
    ModelCallRequest,
    ModelRate,
    ModelRoute,
    PriceBook,
    ProviderNotReached,
    ProviderResponse,
    RegionalBudgetStores,
    TransportFailure,
)
from gateway.router import MAX_NESTING_DEPTH, MAX_REQUEST_BYTES  # noqa: E402

# Synthetic rates, not real prices: one micro-USD per token on `mid`, two on `frontier`.
RATES = {"mid": ModelRate(tier="mid", input_micro_usd_per_mtok=1_000_000, output_micro_usd_per_mtok=1_000_000),
         "frontier": ModelRate(tier="frontier", input_micro_usd_per_mtok=2_000_000,
                               output_micro_usd_per_mtok=2_000_000),
         "small": ModelRate(tier="small", input_micro_usd_per_mtok=1_000_000, output_micro_usd_per_mtok=1_000_000),
         "code": DEFAULT_ASSUMED_RATES["code"]}
MID_A = ModelRoute(tier="mid", model_id="synthetic-mid-a", provider="synthetic")
MID_B = ModelRoute(tier="mid", model_id="synthetic-mid-b", provider="synthetic")
FRONTIER = ModelRoute(tier="frontier", model_id="synthetic-frontier", provider="synthetic")
BIG = BudgetPolicy(max_cost_micro_usd=10**9)


class RecordingStore(LocalBudgetStore):
    """Records every reservation the router asks for (cost, tokens)."""

    def __init__(self) -> None:
        super().__init__()
        self.reserved: list[tuple[int, int]] = []

    def reserve(self, tenant_id, layers, *, cost_micro_usd, tokens, attribution, ttl_s):
        hold = super().reserve(tenant_id, layers, cost_micro_usd=cost_micro_usd, tokens=tokens,
                               attribution=attribution, ttl_s=ttl_s)
        self.reserved.append((cost_micro_usd, tokens))
        return hold

    def held_tokens(self, tenant_id: str = "t_a") -> int:
        return sum(s.tokens for s in self.attribution(tenant_id).held_by_agent.values())


def _ctx(tenant: str = "t_a", **kw) -> GatewayContext:
    base = dict(tenant_id=tenant, actor_kind="agent", actor_id="agent_x", correlation_id="corr_1", session_id="s1",
                agent_id="ag_1", run_id="run_1")
    base.update(kw)
    return GatewayContext(**base)


def _meter(events: list | None = None, tenant_policy: BudgetPolicy = BIG) -> GatewayMeter:
    meter = GatewayMeter(price_book=PriceBook(tier_rates=RATES), default_budget=tenant_policy,
                         event_sink=(events if events is not None else []).append,  # a regional router needs one
                         required_layers=frozenset({"platform", "tenant"}))
    meter.set_platform_budget(BIG)
    return meter


def _caller_of(ctx: GatewayContext) -> dict:
    """The body `caller` that matches a verified context (contract section 2)."""
    ids = ("tenant_id", "actor_kind", "actor_id", "token_id", "session_id", "on_behalf_of", "agent_id", "run_id",
           "thread_id", "correlation_id")
    caller = {k: getattr(ctx, k) for k in ids if getattr(ctx, k) is not None}
    caller["role_ids"] = list(ctx.role_ids)
    return caller


class _AutoCallerRouter(MeteredGatewayRouter):
    """Test helper (#818 fix round 1, M1): a regional router requires the body `caller`; tests about other rules
    send the one that matches their context. The caller rules themselves use the plain router."""

    def execute(self, ctx, request, **kw):
        if request.caller is None:
            request = dataclasses.replace(request, caller=_caller_of(ctx))
        return super().execute(ctx, request, **kw)


def _router(meter: GatewayMeter, store: LocalBudgetStore, transport, *, routes=None, framing: int = 0,
            auto_caller: bool = True, **kw) -> MeteredGatewayRouter:
    cls = _AutoCallerRouter if auto_caller else MeteredGatewayRouter
    return cls(meter=meter, routes=routes or {"mid": MID_A}, transport=transport,
               budget_stores=RegionalBudgetStores({"r1": store}, lambda t: "r1"), hold_ttl_s=60,
               max_attempt_timeout_s=10, alert_sink=lambda alert: None, input_framing_tokens=framing, **kw)


def _ok(inp: int = 1, out: int = 1, seen: list | None = None):
    def run(route, req, ctx):
        if seen is not None:
            seen.append((route.model_id, req.max_output_tokens))
        return ProviderResponse(output=f"ok:{route.model_id}", input_tokens=inp, output_tokens=out)
    return run


def _nested(depth: int) -> list:
    """A list nested `depth` containers deep: `[]` is depth 1."""
    value: list = []
    for _ in range(depth - 1):
        value = [value]
    return value


def _req(payload="", inp: int = 1, out: int = 1, **kw) -> ModelCallRequest:
    return ModelCallRequest(tier="mid", purpose="agent", payload=payload, estimated_input_tokens=inp,
                            estimated_output_tokens=out, **kw)


def _caller(**over) -> dict:
    base = {"tenant_id": "t_a", "actor_kind": "agent", "actor_id": "agent_x", "correlation_id": "corr_1",
            "role_ids": [], "session_id": "s1", "agent_id": "ag_1", "run_id": "run_1"}
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


class CallerMismatchTests(unittest.TestCase):
    def _refused(self, ctx: GatewayContext, request: ModelCallRequest, reason: str = "caller_mismatch") -> None:
        events: list = []
        seen: list = []
        store = RecordingStore()
        router = _router(_meter(events), store, _ok(seen=seen))
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(ctx, request)
        self.assertEqual((err.exception.code, err.exception.reason), ("invalid_request", reason))
        self.assertTrue(err.exception.reservation_released)
        self.assertEqual((seen, store.reserved, events), ([], [], []))
        for value in ("t_b", "agent_y", "tok_9"):  # no caller text in the refusal
            self.assertNotIn(value, str(err.exception))

    def test_a_matching_caller_is_served(self) -> None:
        seen: list = []
        router = _router(_meter(), RecordingStore(), _ok(seen=seen))
        ctx = _ctx(actor_kind="user", actor_id="m_1", token_id="tok_1", role_ids=("r2", "r1"), agent_id=None,
                   run_id=None)
        caller = _caller(actor_kind="user", actor_id="m_1", token_id="tok_1", role_ids=["r1", "r2"], agent_id=None,
                         run_id=None)
        self.assertEqual(router.execute(ctx, _req(caller=caller)).output, "ok:synthetic-mid-a")
        self.assertEqual(len(seen), 1)

    def test_any_difference_is_refused_before_anything_is_reserved(self) -> None:
        for field, value in (("tenant_id", "t_b"), ("actor_id", "agent_y"), ("agent_id", "agent_y"),
                             ("session_id", "s9"), ("role_ids", ["r9"])):
            with self.subTest(field=field):
                self._refused(_ctx(), _req(caller=_caller(**{field: value})))

    def test_an_id_on_one_side_only_is_refused(self) -> None:
        self._refused(_ctx(run_id=None), _req(caller=_caller()))  # run id only in the body
        self._refused(_ctx(), _req(caller=_caller(run_id=None)))  # run id only in the principal
        self._refused(_ctx(thread_id="th_1"), _req(caller=_caller()))

    def test_token_id_is_required_for_a_user_and_forbidden_otherwise(self) -> None:
        user = dict(actor_kind="user", actor_id="m_1", agent_id=None, run_id=None)
        self._refused(_ctx(**user), _req(caller=_caller(**user)))
        self._refused(_ctx(), _req(caller=_caller(token_id="tok_9")))
        # Fix round 1 (L8): a verified context carries `token_id` only for a user actor.
        from gateway import TenantContextError
        with self.assertRaises(TenantContextError):
            _ctx(token_id="tok_9")

    def test_a_user_context_without_a_token_id_is_refused_on_a_regional_router(self) -> None:
        # Fix round 1 (L8): the required body `caller` must carry the user's token id and match the context.
        self._refused(_ctx(actor_kind="user", actor_id="m_1", agent_id=None, run_id=None), _req())

    def test_a_regional_router_requires_the_body_caller(self) -> None:
        # Fix round 1 (M1): `caller` is required (contract section 2); a regional router refuses it missing.
        events: list = []
        seen: list = []
        store = RecordingStore()
        router = _router(_meter(events), store, _ok(seen=seen), auto_caller=False)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req())
        self.assertEqual((err.exception.code, err.exception.reason), ("invalid_request", "schema"))
        self.assertEqual((seen, store.reserved, events), ([], [], []))

    def test_the_body_agent_id_must_match_the_run_token(self) -> None:
        self._refused(_ctx(), _req(agent_id="agent_y"))
        # No run token in the context (the Operate port today, a default router with no body caller): the body
        # value stays an event-only fallback.
        events: list = []
        MeteredGatewayRouter(meter=_meter(events), routes={"mid": MID_A}, transport=_ok()).execute(
            _ctx(agent_id=None, run_id=None), _req(agent_id="agent_y"))
        self.assertEqual(events[0]["data"]["agent_id"], "agent_y")

    def test_the_body_agent_id_must_match_the_body_caller(self) -> None:
        # Fix round 1 (L1): no run token, a caller that matches the context, and a different body `agent_id`.
        ctx = _ctx(agent_id=None, run_id=None)
        self._refused(ctx, _req(agent_id="agent_y", caller=_caller(agent_id=None, run_id=None)))

    def test_mismatch_comes_before_any_budget_refusal(self) -> None:
        events: list = []
        meter = GatewayMeter(price_book=PriceBook(tier_rates=RATES), event_sink=events.append,
                             required_layers=frozenset({"platform", "tenant"}))  # no policies: policy_missing
        router = _router(meter, RecordingStore(), _ok())
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(caller=_caller(tenant_id="t_b")))
        self.assertEqual(err.exception.reason, "caller_mismatch")

    def test_a_malformed_caller_is_a_schema_refusal(self) -> None:
        for caller in ("t_a", _caller(extra="x"), _caller(actor_id=7), _caller(role_ids="r1"),
                       _caller(role_ids=[1])):
            with self.subTest(caller=caller):
                self._refused(_ctx(), _req(caller=caller), reason="schema")


class InputBoundTests(unittest.TestCase):
    def test_the_input_hold_is_the_utf8_byte_count_not_the_estimate(self) -> None:
        store = RecordingStore()
        _router(_meter(), store, _ok()).execute(_ctx(), _req(payload="مرحبا", inp=1, out=10))
        self.assertEqual(store.reserved, [(10 + 10, 10 + 10)])  # 5 Arabic letters are 10 UTF-8 bytes

    def test_a_larger_caller_estimate_is_kept(self) -> None:
        store = RecordingStore()
        _router(_meter(), store, _ok()).execute(_ctx(), _req(payload="ab", inp=50, out=10))
        self.assertEqual(store.reserved, [(60, 60)])

    def test_structured_payloads_are_measured_canonically_with_framing_per_block_and_tool(self) -> None:
        @dataclass(frozen=True)
        class Body:
            blocks: tuple
            tools: tuple

        store = RecordingStore()
        payload = Body(blocks=("a", "b"), tools=("t",))
        canonical = '{"blocks":["a","b"],"tools":["t"]}'.encode()
        _router(_meter(), store, _ok(), framing=4).execute(_ctx(), _req(payload=payload, inp=1, out=10))
        self.assertEqual(store.reserved, [(len(canonical) + 3 * 4 + 10, len(canonical) + 3 * 4 + 10)])

    def test_unmeasurable_or_oversized_input_is_refused_before_reserving(self) -> None:
        # Fix round 2 (item 15): one level over the explicit cap, not a depth only the interpreter refuses. A literal,
        # not the imported cap: a raised cap then fails here at once instead of building a deeper list (#818 Lows).
        deep = _nested(101)
        cycle: dict = {}
        cycle["self"] = cycle
        for payload in ("x" * (MAX_REQUEST_BYTES + 1), b"x" * (MAX_REQUEST_BYTES + 1), "\ud800", {"k": object()},
                        deep, {"k": deep}, cycle, {1: "a", "b": 2}):
            with self.subTest(kind=type(payload).__name__, size=len(payload)):
                seen: list = []
                store = RecordingStore()
                with self.assertRaises(ModelCallRefused) as err:
                    _router(_meter(), store, _ok(seen=seen)).execute(_ctx(), _req(payload=payload))
                self.assertEqual((err.exception.code, err.exception.reason), ("invalid_request", "schema"))
                self.assertEqual((seen, store.reserved), ([], []))

    def test_the_nesting_cap_is_100_containers(self) -> None:
        self.assertEqual(MAX_NESTING_DEPTH, 100)  # #818 Low 1: the tests below use the literals 100 and 101

    def test_a_payload_nested_exactly_to_the_cap_is_measured(self) -> None:
        store = RecordingStore()
        payload = _nested(100)
        size = len(json.dumps(payload, separators=(",", ":")).encode())
        _router(_meter(), store, _ok()).execute(_ctx(), _req(payload=payload, inp=1, out=10))
        self.assertEqual(store.reserved, [(size + 10, size + 10)])

    # Fix round 2 (item 5): an oversized str is refused on its length, before a byte of it is encoded.
    def test_an_oversized_str_is_refused_before_it_is_encoded(self) -> None:
        encoded: list = []

        class Text(str):
            def encode(self, *args, **kw):
                encoded.append(len(self))
                return super().encode(*args, **kw)

        for router in (_router(_meter(), RecordingStore(), _ok()),
                       MeteredGatewayRouter(meter=_meter(), routes={"mid": MID_A}, transport=_ok())):
            with self.subTest(regional=router._caller_required), self.assertRaises(ModelCallRefused) as err:
                router.execute(_ctx(), _req(payload=Text("x" * (MAX_REQUEST_BYTES + 1))))
            self.assertEqual((err.exception.code, err.exception.reason), ("invalid_request", "schema"))
        self.assertEqual(encoded, [])

    def test_a_regional_router_needs_the_framing_allowance(self) -> None:
        with self.assertRaises(ValueError):
            MeteredGatewayRouter(meter=_meter(), routes={"mid": MID_A}, transport=_ok(),
                                 budget_stores=RegionalBudgetStores({"r1": LocalBudgetStore()}, lambda t: "r1"),
                                 hold_ttl_s=60, max_attempt_timeout_s=10, alert_sink=lambda alert: None)


class DefaultRouterInputBoundTests(unittest.TestCase):
    def test_a_default_router_applies_the_byte_bound_only_with_a_framing_allowance(self) -> None:
        # Without an allowance the PLT-025 estimate stays the hold (the Operate port's tests rely on it).
        for framing, expected in ((None, 1 + 10), (2, 100 + 2 + 10)):
            with self.subTest(framing=framing):
                meter = _meter()
                held: list = []

                def transport(route, req, ctx):
                    held.append(meter.budget_store.attribution("t_a").held_by_agent["ag_1"].tokens)
                    return ProviderResponse("ok", 1, 1)

                MeteredGatewayRouter(meter=meter, routes={"mid": MID_A}, transport=transport,
                                     input_framing_tokens=framing).execute(_ctx(), _req(payload="x" * 100, out=10))
                self.assertEqual(held, [expected])


class DirectRecordCallTests(unittest.TestCase):
    """Spend recorded through `GatewayMeter.record_call` without the router reaches the meter's budget store."""

    def _usage(self, tokens: int):
        from gateway import CallUsage
        return CallUsage(model_id="synthetic-mid-a", tier="mid", purpose="agent", input_tokens=tokens,
                         output_tokens=0)

    def test_direct_spend_is_seen_by_later_reservations(self) -> None:
        for enforce in (True, False):
            with self.subTest(enforce=enforce):
                meter = _meter(tenant_policy=BudgetPolicy(max_cost_micro_usd=100))
                meter.record_call(_ctx(), self._usage(60), enforce_budget=enforce)
                self.assertEqual(meter.budget_store.attribution("t_a").committed_by_agent["ag_1"].tokens, 60)
                router = MeteredGatewayRouter(meter=meter, routes={"mid": MID_A}, transport=_ok())
                with self.assertRaises(BudgetRefusedError):
                    router.execute(_ctx(), _req(inp=25, out=25))

    def test_direct_spend_over_a_store_cap_is_refused_and_not_recorded(self) -> None:
        events: list = []
        meter = _meter(events)
        meter.set_platform_budget(BudgetPolicy(max_cost_micro_usd=50))  # a layer the PLT-025 ledger does not know
        with self.assertRaises(BudgetRefusedError) as err:
            meter.record_call(_ctx(), self._usage(60))
        self.assertEqual(err.exception.scope, "platform")
        self.assertEqual((events, meter.calls_for_tenant("t_a")), ([], ()))
        self.assertEqual(sum(v.tokens for v in meter.budget_store.attribution("t_a").held_by_agent.values()), 0)

    def test_settling_an_unsettled_meter_charge_does_not_charge_the_store_again(self) -> None:
        meter = _meter()
        meter.record_call(_ctx(), self._usage(60), charge_store=False)
        self.assertEqual(meter.budget_store.attribution("t_a").committed_by_agent, {})
        self.assertEqual(len(meter.calls_for_tenant("t_a")), 1)

    def test_a_router_call_is_counted_once(self) -> None:
        meter = _meter()
        MeteredGatewayRouter(meter=meter, routes={"mid": MID_A}, transport=_ok(3, 4)).execute(_ctx(), _req())
        self.assertEqual(meter.budget_store.attribution("t_a").committed_by_agent["ag_1"].tokens, 7)


class FixRound1Tests(unittest.TestCase):
    """#818 round-1 review (Claude Fable 5.2): M1, M3, M4 (a) to (d), L2, L6 and the `_finish` template."""

    def _usage(self, tokens: int):
        from gateway import CallUsage
        return CallUsage(model_id="synthetic-mid-a", tier="mid", purpose="agent", input_tokens=tokens,
                         output_tokens=0)

    # M1: a default router still refuses what the contract calls `schema`.
    def test_a_default_router_refuses_oversized_or_surrogate_input(self) -> None:
        for payload in ("x" * (1024 * 1024 + 1), "\ud800", {"k": "\udc00"}, ["y" * (1024 * 1024)]):
            with self.subTest(kind=type(payload).__name__):
                events: list = []
                seen: list = []
                router = MeteredGatewayRouter(meter=_meter(events), routes={"mid": MID_A}, transport=_ok(seen=seen))
                with self.assertRaises(ModelCallRefused) as err:
                    router.execute(_ctx(), _req(payload=payload))
                self.assertEqual((err.exception.code, err.exception.reason), ("invalid_request", "schema"))
                self.assertEqual((seen, events), ([], []))

    def test_a_default_router_still_serves_values_json_cannot_hold(self) -> None:
        # The Operate port's payload may carry such values (its own estimate uses `str`); only a regional router,
        # which measures the hold, refuses them (InputBoundTests).
        from decimal import Decimal
        router = MeteredGatewayRouter(meter=_meter(), routes={"mid": MID_A}, transport=_ok())
        self.assertEqual(router.execute(_ctx(), _req(payload={"amount": Decimal("1.5")})).output, "ok:synthetic-mid-a")

    # Fix round 2 (Fable r2 Low): a value whose `__str__` raises on the lenient path is `schema`, not a raw error.
    def test_a_payload_whose_str_raises_is_refused_on_a_default_router(self) -> None:
        class Broken:
            def __str__(self) -> str:
                raise RuntimeError("synthetic")

        events: list = []
        seen: list = []
        router = MeteredGatewayRouter(meter=_meter(events), routes={"mid": MID_A}, transport=_ok(seen=seen))
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(payload={"k": Broken()}))
        self.assertEqual((err.exception.code, err.exception.reason, err.exception.reservation_released),
                         ("invalid_request", "schema", True))
        self.assertEqual((seen, events), ([], []))

    # L6: the size check stops at the limit instead of building the whole body first.
    def test_the_size_check_stops_at_the_limit(self) -> None:
        touched: list = []

        class Late:
            def __str__(self) -> str:
                touched.append(1)
                return "late"

        router = MeteredGatewayRouter(meter=_meter(), routes={"mid": MID_A}, transport=_ok())
        with self.assertRaises(ModelCallRefused):
            router.execute(_ctx(), _req(payload=["y" * (1024 * 1024 + 1), Late()]))
        self.assertEqual(touched, [])

    # L2: `code` is never a model, so its payload is not bounded or held.
    def test_a_code_call_is_not_bounded_by_its_payload(self) -> None:
        store = RecordingStore()
        code = ModelRoute(tier="code", model_id="synthetic-code", provider="synthetic")
        router = _router(_meter(), store, _ok(0, 0), routes={"code": code}, framing=4)
        router.execute(_ctx(), ModelCallRequest(tier="code", purpose="agent", payload="x" * 100))
        self.assertEqual(store.reserved, [])

    # M4 (d) and the `_finish` template: a charged attempt is metered at the lowered limit it was held at.
    def _lowered(self, transport) -> tuple[list, RecordingStore]:
        events: list = []
        store = RecordingStore()
        router = _router(_meter(events, tenant_policy=BudgetPolicy(max_cost_micro_usd=410)), store, transport)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(payload="x" * 100, max_output_tokens=1000, min_output_tokens=100))
        self.assertFalse(err.exception.reservation_released)
        return events, store

    def test_a_charged_timeout_is_metered_at_the_lowered_limit(self) -> None:
        def timeout(route, req, ctx):
            raise TimeoutError()

        events, store = self._lowered(timeout)
        self.assertEqual(len(events), 1)
        self.assertEqual((events[0]["data"]["output_tokens"], events[0]["data"]["cost_micro_usd"]), (310, 410))
        self.assertEqual(store.attribution("t_a").committed_by_agent["ag_1"].cost_micro_usd, 410)

    def test_an_unusable_reply_is_metered_at_the_lowered_limit(self) -> None:
        events, store = self._lowered(lambda route, req, ctx: ProviderResponse("x", -1, 1))  # negative usage
        self.assertEqual(len(events), 1)
        self.assertEqual((events[0]["data"]["output_tokens"], events[0]["data"]["cost_micro_usd"]), (310, 410))
        self.assertEqual(store.attribution("t_a").committed_by_agent["ag_1"].cost_micro_usd, 410)

    # M3: without `enforce_budget` the spend already happened, so its event is never dropped.
    def test_unenforced_spend_of_a_latched_tenant_is_still_metered(self) -> None:
        from gateway.budget_store import UnsettledCharge
        events: list = []
        meter = _meter(events)
        store = meter.budget_store
        store.record_unsettled(UnsettledCharge("op_x", "t_a", None, 1, 1, charge_due=False, event_due=True))
        # M4 (b): with `enforce_budget` the latch refuses before anything is recorded.
        with self.assertRaises(BudgetRefusedError) as err:
            meter.record_call(_ctx(), self._usage(60))
        self.assertEqual(err.exception.reason, "meter_unavailable")
        self.assertEqual(events, [])
        meter.record_call(_ctx(), self._usage(60), enforce_budget=False)  # slice B: the store itself is fine
        self.assertEqual(len(events), 1)
        self.assertEqual(store.attribution("t_a").committed_by_agent["ag_1"].tokens, 60)
        self.assertEqual([c.charge_id for c in store.settle_unsettled("t_a")], ["op_x"])

    def test_unenforced_spend_with_an_unresolvable_layer_is_still_metered(self) -> None:
        events: list = []
        meter = GatewayMeter(price_book=PriceBook(tier_rates=RATES), event_sink=events.append,
                             required_layers=frozenset({"platform", "tenant"}))  # no policies: policy_missing
        with self.assertLogs("gateway.metering", level="WARNING") as logs:
            meter.record_call(_ctx(), self._usage(60), enforce_budget=False)
        self.assertEqual(len(events), 1)
        self.assertIn("reason=policy_missing", logs.output[0])
        # A configuration gap is not a store failure: nothing is unsettled.
        self.assertEqual(meter.budget_store.settle_unsettled("t_a"), ())
        with self.assertRaises(BudgetRefusedError):  # with `enforce_budget` it still refuses, nothing recorded
            meter.record_call(_ctx(), self._usage(60))
        self.assertEqual(len(events), 1)

    # Fix round 2 (item 2): one missing layer does not drop the charge on the layers that resolve.
    def test_unenforced_spend_charges_every_layer_that_resolves(self) -> None:
        from gateway import BudgetLayer, Spend
        cap = BudgetPolicy(max_cost_micro_usd=1000, max_total_tokens=1000)
        events: list = []
        meter = GatewayMeter(price_book=PriceBook(tier_rates=RATES), default_budget=cap,
                             event_sink=events.append,
                             required_layers=frozenset({"platform", "tenant", "session"}))  # no session policy
        meter.set_platform_budget(cap)
        store = meter.budget_store
        ctx = _ctx(actor_kind="user", actor_id="u_1", token_id="tok_secret_sentinel", agent_id=None, run_id=None)
        with self.assertLogs("gateway.metering", level="WARNING") as logs:
            meter.record_call(ctx, self._usage(60), enforce_budget=False)
        self.assertEqual(len(events), 1)
        platform = BudgetLayer(kind="platform", layer_id="platform", policy=cap)
        tenant = BudgetLayer(kind="tenant", layer_id="t_a", policy=cap)
        for layer in (platform, tenant):
            with self.subTest(layer=layer.kind):
                self.assertEqual(store.headroom("t_a", (layer,)), Spend(940, 940))
        self.assertEqual(store.settle_unsettled("t_a"), ())
        self.assertEqual(len(logs.output), 1)
        self.assertIn("layer=session reason=policy_missing", logs.output[0])
        self.assertNotIn("tok_secret_sentinel", "".join(logs.output))
        with self.assertRaises(BudgetRefusedError) as err:  # with `enforce_budget` it still refuses
            meter.record_call(ctx, self._usage(60))
        self.assertEqual((err.exception.reason, err.exception.scope), ("policy_missing", "session"))
        self.assertEqual(len(events), 1)

    # M4 (c): a failed store write after the event latches the tenant.
    def test_a_failed_store_write_latches_the_tenant(self) -> None:
        for enforce in (True, False):
            with self.subTest(enforce=enforce):
                events: list = []
                meter = _meter(events)
                store = meter.budget_store

                def broken(*args, **kw):
                    raise ConnectionError("write lost")

                store.commit = broken
                store.charge_unreserved = broken
                if enforce:
                    with self.assertRaises(BudgetRefusedError) as err:
                        meter.record_call(_ctx(), self._usage(60))
                    self.assertFalse(err.exception.reservation_released)
                else:
                    meter.record_call(_ctx(), self._usage(60), enforce_budget=False)
                self.assertEqual(len(events), 1)
                # The replay fails the same way, so the charge stays due; its event is already out.
                self.assertEqual([(c.stage, c.tokens, c.event_due) for c in store.settle_unsettled("t_a")],
                                 [("commit", 60, False)])
                with self.assertRaises(BudgetRefusedError) as err:
                    meter.record_call(_ctx(), self._usage(1))
                self.assertEqual(err.exception.reason, "meter_unavailable")

    # Slice B: the meter's hold is never marked sent, so when it is gone nothing says the cost was counted.
    def test_a_failed_meter_commit_whose_hold_is_gone_waits_for_a_person(self) -> None:
        meter = _meter([])
        store = meter.budget_store
        real = store.commit

        def broken(*args, **kw):
            raise ConnectionError("write lost")
        store.commit = broken
        with self.assertRaises(BudgetRefusedError):
            meter.record_call(_ctx(), self._usage(60))
        (charge,) = store.settle_unsettled("t_a")
        store.commit = real
        store.release(charge.hold_id, tenant_id="t_a")  # it ends free, as an unsent hold does at its TTL
        self.assertEqual([c.stage for c in store.settle_unsettled("t_a")], ["stuck"])
        with self.assertRaises(BudgetRefusedError):
            meter.record_call(_ctx(), self._usage(1))

    # M4 (a): the store hold is released when the meter's own check refuses.
    def test_the_store_hold_is_released_when_the_meter_check_refuses(self) -> None:
        events: list = []
        meter = _meter(events, tenant_policy=BudgetPolicy(max_cost_micro_usd=100))
        meter.record_call(_ctx(), self._usage(60), charge_store=False)  # the meter's ledger knows 60, the store 0
        from gateway import BudgetExceededError
        with self.assertRaises(BudgetExceededError):
            meter.record_call(_ctx(), self._usage(60))  # the store holds 60, the ledger refuses 120 > 100
        attribution = meter.budget_store.attribution("t_a")
        self.assertEqual(sum(v.tokens for v in attribution.held_by_agent.values()), 0)
        self.assertEqual(len(events), 1)


class OutputLimitTests(unittest.TestCase):
    def test_the_output_limit_drops_to_what_the_budget_affords(self) -> None:
        seen: list = []
        store = RecordingStore()
        router = _router(_meter(tenant_policy=BudgetPolicy(max_cost_micro_usd=410)), store, _ok(seen=seen))
        router.execute(_ctx(), _req(payload="x" * 100, max_output_tokens=1000, min_output_tokens=100))
        self.assertEqual(seen, [("synthetic-mid-a", 310)])  # the provider is told the lowered limit
        self.assertEqual(store.reserved, [(410, 410)])

    def test_the_lowered_limit_counts_earlier_spend(self) -> None:
        seen: list = []
        router = _router(_meter(tenant_policy=BudgetPolicy(max_cost_micro_usd=510)), RecordingStore(),
                         _ok(50, 50, seen=seen))
        router.execute(_ctx(), _req(inp=50, out=50))  # 100 spent
        router.execute(_ctx(), _req(payload="x" * 100, max_output_tokens=1000, min_output_tokens=100))
        self.assertEqual(seen[-1], ("synthetic-mid-a", 310))

    def test_the_shared_platform_layer_never_sets_the_limit(self) -> None:
        seen: list = []
        meter = _meter()
        meter.set_platform_budget(BudgetPolicy(max_cost_micro_usd=410))
        router = _router(meter, RecordingStore(), _ok(seen=seen))
        with self.assertRaises(BudgetRefusedError) as err:  # refused, not lowered to the platform's headroom
            router.execute(_ctx(), _req(payload="x" * 100, max_output_tokens=1000, min_output_tokens=100))
        self.assertEqual((err.exception.scope, err.exception.limit_value, err.exception.current_value),
                         ("platform", 0, 0))
        self.assertEqual(seen, [])

    def test_the_full_limit_is_kept_when_it_fits(self) -> None:
        seen: list = []
        _router(_meter(), RecordingStore(), _ok(seen=seen)).execute(
            _ctx(), _req(payload="x", max_output_tokens=1000, min_output_tokens=10))
        self.assertEqual(seen, [("synthetic-mid-a", 1000)])

    def test_below_min_output_is_refused_with_nothing_held(self) -> None:
        for policy, kw in ((BudgetPolicy(max_cost_micro_usd=150), dict(max_output_tokens=1000, min_output_tokens=100)),
                           (BudgetPolicy(max_total_tokens=500), dict(max_output_tokens=1000))):  # min defaults to max
            with self.subTest(kw=kw):
                seen: list = []
                store = RecordingStore()
                router = _router(_meter(tenant_policy=policy), store, _ok(seen=seen))
                with self.assertRaises(BudgetRefusedError) as err:
                    router.execute(_ctx(), _req(payload="x" * 100, **kw))
                self.assertEqual((err.exception.reason, err.exception.scope), ("exceeded", "tenant"))
                self.assertTrue(err.exception.reservation_released)
                self.assertEqual((seen, store.reserved, store.held_tokens()), ([], [], 0))

    def test_output_limits_are_checked(self) -> None:
        for kw, reason in ((dict(max_output_tokens=0), "schema"), (dict(max_output_tokens=32001), "schema"),
                           (dict(max_output_tokens=10, min_output_tokens=0), "schema"),
                           (dict(max_output_tokens=10, min_output_tokens=11), "limit"),
                           (dict(min_output_tokens=5), "schema")):
            with self.subTest(kw=kw):
                store = RecordingStore()
                with self.assertRaises(ModelCallRefused) as err:
                    _router(_meter(), store, _ok()).execute(_ctx(), _req(**kw))
                self.assertEqual((err.exception.code, err.exception.reason), ("invalid_request", reason))
                self.assertEqual(store.reserved, [])


class FallbackTests(unittest.TestCase):
    def _chain_transport(self, outcomes: dict, seen: list):
        def run(route, req, ctx):
            seen.append(route.model_id)
            result = outcomes[route.model_id]
            if isinstance(result, BaseException):
                raise result
            return result
        return run

    def test_provider_not_reached_releases_and_falls_back(self) -> None:
        events: list = []
        seen: list = []
        store = RecordingStore()
        router = _router(_meter(events), store, self._chain_transport(
            {"synthetic-mid-a": ProviderNotReached(), "synthetic-mid-b": ProviderResponse("ok", 3, 4)}, seen),
            routes={"mid": (MID_A, MID_B)})
        result = router.execute(_ctx(), _req(inp=5, out=5))
        self.assertEqual((result.output, result.attempts, result.fallback_used), ("ok", 2, True))
        self.assertEqual(seen, ["synthetic-mid-a", "synthetic-mid-b"])
        self.assertEqual(len(events), 1)
        self.assertEqual(store.attribution("t_a").committed_by_agent["ag_1"].tokens, 7)
        self.assertEqual(store.held_tokens(), 0)

    def test_each_attempt_reserves_at_its_own_price(self) -> None:
        store = RecordingStore()
        router = _router(_meter(), store, self._chain_transport(
            {"synthetic-mid-a": ProviderNotReached(), "synthetic-frontier": ProviderResponse("ok", 1, 1)}, []),
            routes={"mid": (MID_A, FRONTIER)})
        result = router.execute(_ctx(), _req(inp=5, out=5))
        self.assertEqual(store.reserved, [(10, 10), (20, 10)])
        self.assertEqual((result.tier, result.model_id), ("frontier", "synthetic-frontier"))

    def test_a_timeout_after_send_is_charged_then_falls_back(self) -> None:
        events: list = []
        store = RecordingStore()
        router = _router(_meter(events), store, self._chain_transport(
            {"synthetic-mid-a": TimeoutError(), "synthetic-mid-b": ProviderResponse("ok", 3, 4)}, []),
            routes={"mid": (MID_A, MID_B)})
        result = router.execute(_ctx(), _req(inp=5, out=5))
        self.assertEqual((result.output, result.attempts), ("ok", 2))
        self.assertEqual(len(events), 2)  # the charged attempt and the reply, each metered once
        self.assertEqual(store.attribution("t_a").committed_by_agent["ag_1"].tokens, 10 + 7)

    def test_a_refused_reservation_after_a_charged_attempt_reports_the_charge(self) -> None:
        events: list = []
        store = RecordingStore()
        router = _router(_meter(events, tenant_policy=BudgetPolicy(max_cost_micro_usd=25)), store,
                         self._chain_transport({"synthetic-mid-a": TimeoutError(),
                                                "synthetic-frontier": ProviderResponse("ok", 1, 1)}, []),
                         routes={"mid": (MID_A, FRONTIER)})
        with self.assertRaises(BudgetRefusedError) as err:
            router.execute(_ctx(), _req(inp=5, out=5))  # 10 charged, then 20 does not fit under 25
        self.assertEqual(err.exception.reason, "exceeded")
        self.assertFalse(err.exception.reservation_released)
        self.assertEqual(len(events), 1)

    def test_the_chain_is_at_most_three_attempts(self) -> None:
        # Fix round 1 (L5): a longer chain is refused when the router is built, not cut silently.
        four = {"mid": tuple(ModelRoute(tier="mid", model_id=f"m{i}", provider="synthetic") for i in range(4))}
        with self.assertRaises(ValueError):
            _router(_meter(), RecordingStore(), _ok(), routes=four)
        seen: list = []
        three = {"mid": four["mid"][:3]}
        router = _router(_meter(), RecordingStore(),
                         self._chain_transport({f"m{i}": ProviderNotReached() for i in range(3)}, seen), routes=three)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req())
        self.assertEqual((err.exception.code, err.exception.reason), ("model_unavailable", "chain_exhausted"))
        self.assertTrue(err.exception.reservation_released)
        self.assertEqual(seen, ["m0", "m1", "m2"])

    def test_only_a_transport_failure_falls_back(self) -> None:
        # Fix round 1 (H1): contract section 7 and ADR-0053 decision 3. Any other error is charged once and ends.
        # `TransportFailure` comes from the package export (fix round 2), which PLT-009 adapters import.

        class ProviderRefusal(Exception):
            pass

        chain = {"mid": (MID_A, MID_B, FRONTIER)}
        for error in (ValueError("bad"), ProviderRefusal(), RuntimeError("bug")):
            with self.subTest(error=type(error).__name__):
                events: list = []
                seen: list = []
                store = RecordingStore()
                router = _router(_meter(events), store, self._chain_transport(
                    {"synthetic-mid-a": error, "synthetic-mid-b": ProviderResponse("ok", 1, 1),
                     "synthetic-frontier": ProviderResponse("ok", 1, 1)}, seen), routes=chain)
                with self.assertRaises(ModelCallRefused) as err:
                    router.execute(_ctx(), _req(inp=5, out=5))
                self.assertEqual((err.exception.code, err.exception.reason, err.exception.reservation_released),
                                 ("model_unavailable", "chain_exhausted", False))
                self.assertEqual(seen, ["synthetic-mid-a"])
                self.assertEqual(len(events), 1)
                self.assertEqual(store.attribution("t_a").committed_by_agent["ag_1"].tokens, 10)
                self.assertEqual(store.held_tokens(), 0)
        for error in (TransportFailure(), ConnectionResetError(), TimeoutError()):
            with self.subTest(error=type(error).__name__):
                seen = []
                router = _router(_meter(), RecordingStore(), self._chain_transport(
                    {"synthetic-mid-a": error, "synthetic-mid-b": ProviderResponse("ok", 1, 1)}, seen),
                    routes={"mid": (MID_A, MID_B)})
                self.assertEqual(router.execute(_ctx(), _req(inp=5, out=5)).attempts, 2)

    def test_attempts_share_the_call_id_and_have_their_own_event_ids(self) -> None:
        # Fix round 1 (L3): documented, not changed; an attempt number lands with `fallback_from` logging.
        events: list = []
        router = _router(_meter(events), RecordingStore(), self._chain_transport(
            {"synthetic-mid-a": TimeoutError(), "synthetic-mid-b": ProviderResponse("ok", 3, 4)}, []),
            routes={"mid": (MID_A, MID_B)})
        router.execute(_ctx(), _req(inp=5, out=5), call_id="call_1")
        self.assertEqual(len({e["event_id"] for e in events}), 2)
        self.assertEqual(router._meter.calls_for_tenant("t_a")[0].call_id, "call_1")
        self.assertEqual(router._meter.calls_for_tenant("t_a")[1].call_id, "call_1")

    def test_a_failed_release_is_logged(self) -> None:
        # Fix round 1 (L7): fails closed (the hold stays until its TTL), and an operator sees it.
        class NoRelease(RecordingStore):
            def release(self, hold_id, *, tenant_id):
                raise ConnectionError("store down")

        store = NoRelease()
        router = _router(_meter(), store, self._chain_transport(
            {"synthetic-mid-a": ProviderNotReached(), "synthetic-mid-b": ProviderResponse("ok", 1, 1)}, []),
            routes={"mid": (MID_A, MID_B)})
        with self.assertLogs("gateway.router", level="WARNING") as logs:
            router.execute(_ctx(), _req(inp=5, out=5))
        self.assertIn("release failed", logs.output[0])
        self.assertEqual(store.held_tokens(), 10)  # the first hold still counts against the caps

    def test_an_exhausted_chain_with_a_charged_attempt_reports_the_charge(self) -> None:
        router = _router(_meter(), RecordingStore(), self._chain_transport(
            {"synthetic-mid-a": TimeoutError(), "synthetic-mid-b": ProviderNotReached()}, []),
            routes={"mid": (MID_A, MID_B)})
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req())
        self.assertFalse(err.exception.reservation_released)

    def test_an_unpriced_fallback_entry_refuses_before_anything_is_charged(self) -> None:
        events: list = []
        seen: list = []
        store = RecordingStore()
        unpriced = ModelRoute(tier="frontier", model_id="unpriced-frontier", provider="synthetic")
        meter = GatewayMeter(price_book=PriceBook(tier_rates={"mid": RATES["mid"]}), default_budget=BIG,
                             event_sink=events.append, required_layers=frozenset({"platform", "tenant"}))
        meter.set_platform_budget(BIG)
        # Fix round 1 (L4): refused when the router is built, not per call.
        with self.assertRaises(ValueError):
            _router(meter, store, self._chain_transport({"synthetic-mid-a": TimeoutError()}, seen),
                    routes={"mid": (MID_A, unpriced)})
        self.assertEqual((seen, store.reserved, events), ([], [], []))

    # Fix round 2 (item 5): a non-transport failure ends `chain_exhausted` (the contract's closed reason for
    # `model_unavailable`), charged once and never sent to another entry.
    def test_a_non_transport_failure_ends_chain_exhausted_without_a_retry(self) -> None:
        for error in (TypeError("adapter bug"), PermissionError("provider 403")):
            with self.subTest(error=type(error).__name__):
                events: list = []
                seen: list = []
                store = RecordingStore()
                router = _router(_meter(events), store, self._chain_transport(
                    {"synthetic-mid-a": error, "synthetic-mid-b": ProviderResponse("ok", 1, 1)}, seen),
                    routes={"mid": (MID_A, MID_B)})
                with self.assertRaises(ModelCallRefused) as err:
                    router.execute(_ctx(), _req(inp=5, out=5))
                self.assertEqual((err.exception.code, err.exception.reason, err.exception.reservation_released),
                                 ("model_unavailable", "chain_exhausted", False))
                self.assertIs(err.exception.__cause__, error)
                # #818 Low 2: `ModelCallRefused` has no `retryable` field (the wire flag is set where the refusal is
                # mapped, outside this package). The guarantee is one hold, charged once, nothing left held or resent.
                (cost, tokens), = store.reserved
                committed = store.attribution("t_a").committed_by_agent.values()
                self.assertEqual((sum(c.tokens for c in committed), store.held_tokens()), (tokens, 0))
                self.assertEqual((seen, len(events)), (["synthetic-mid-a"], 1))

    def test_transport_failure_is_exported_for_adapters(self) -> None:
        import gateway
        from gateway.router import ProviderNotReached as RouterNotReached, TransportFailure as RouterFailure
        self.assertIs(gateway.TransportFailure, RouterFailure)
        self.assertIn("TransportFailure", gateway.__all__)
        self.assertTrue(issubclass(RouterNotReached, gateway.TransportFailure))

    def test_a_weaker_fallback_entry_is_rejected(self) -> None:
        small = ModelRoute(tier="small", model_id="synthetic-small", provider="synthetic")
        for routes in ({"mid": (MID_A, small)}, {"mid": ()}, {"mid": (small,)}):
            with self.subTest(routes=routes), self.assertRaises(ValueError):
                _router(_meter(), RecordingStore(), _ok(), routes=routes)


if __name__ == "__main__":
    unittest.main()
