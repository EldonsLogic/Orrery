"""PLT-011 slice 2: caller_mismatch, the UTF-8 byte input bound and the budget-lowered output limit (MG-006), and
per-attempt holds on a fallback chain.

Contract: contracts/model-call.md section 1 rule 2, section 2, section 6.1, 6.2, 6.3, 6.5 and section 7; design:
docs/architecture/model-gateway.md sections 3.2 and 3.3.
"""
from __future__ import annotations

from dataclasses import dataclass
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
)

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
                         event_sink=events.append if events is not None else None,
                         required_layers=frozenset({"platform", "tenant"}))
    meter.set_platform_budget(BIG)
    return meter


def _router(meter: GatewayMeter, store: LocalBudgetStore, transport, *, routes=None, framing: int = 0,
            **kw) -> MeteredGatewayRouter:
    return MeteredGatewayRouter(meter=meter, routes=routes or {"mid": MID_A}, transport=transport,
                                budget_stores=RegionalBudgetStores({"r1": store}, lambda t: "r1"), hold_ttl_s=60,
                                max_attempt_timeout_s=10, alert_sink=lambda alert: None,
                                input_framing_tokens=framing, **kw)


def _ok(inp: int = 1, out: int = 1, seen: list | None = None):
    def run(route, req, ctx):
        if seen is not None:
            seen.append((route.model_id, req.max_output_tokens))
        return ProviderResponse(output=f"ok:{route.model_id}", input_tokens=inp, output_tokens=out)
    return run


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
        self._refused(_ctx(token_id="tok_9"), _req(caller=_caller(token_id="tok_9")))

    def test_the_body_agent_id_must_match_the_run_token(self) -> None:
        self._refused(_ctx(), _req(agent_id="agent_y"))
        # No run token in the context (the Operate port today): the body value stays an event-only fallback.
        router = _router(_meter(), RecordingStore(), _ok())
        router.execute(_ctx(agent_id=None, run_id=None), _req(agent_id="agent_y"))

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
        deep: list = []
        for _ in range(100_000):  # too deep to serialize
            deep = [deep]
        for payload in ("x" * (1024 * 1024 + 1), "\ud800", {"k": object()}, deep, {1: "a", "b": 2}):
            with self.subTest(kind=type(payload).__name__):
                seen: list = []
                store = RecordingStore()
                with self.assertRaises(ModelCallRefused) as err:
                    _router(_meter(), store, _ok(seen=seen)).execute(_ctx(), _req(payload=payload))
                self.assertEqual((err.exception.code, err.exception.reason), ("invalid_request", "schema"))
                self.assertEqual((seen, store.reserved), ([], []))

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
        seen: list = []
        routes = {"mid": tuple(ModelRoute(tier="mid", model_id=f"m{i}", provider="synthetic") for i in range(4))}
        router = _router(_meter(), RecordingStore(),
                         self._chain_transport({f"m{i}": ProviderNotReached() for i in range(4)}, seen), routes=routes)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req())
        self.assertEqual((err.exception.code, err.exception.reason), ("model_unavailable", "chain_exhausted"))
        self.assertTrue(err.exception.reservation_released)
        self.assertEqual(seen, ["m0", "m1", "m2"])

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
        router = _router(meter, store, self._chain_transport({"synthetic-mid-a": TimeoutError()}, seen),
                         routes={"mid": (MID_A, unpriced)})
        with self.assertRaises(KeyError):
            router.execute(_ctx(), _req())
        self.assertEqual((seen, store.reserved, events), ([], [], []))

    def test_a_weaker_fallback_entry_is_rejected(self) -> None:
        small = ModelRoute(tier="small", model_id="synthetic-small", provider="synthetic")
        for routes in ({"mid": (MID_A, small)}, {"mid": ()}, {"mid": (small,)}):
            with self.subTest(routes=routes), self.assertRaises(ValueError):
                _router(_meter(), RecordingStore(), _ok(), routes=routes)


if __name__ == "__main__":
    unittest.main()
