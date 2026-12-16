"""PLT-011: budget store port, local store, reserve/commit/release in the router, attribution, regional selection.

Contract: contracts/model-call.md section 6; design: docs/architecture/model-gateway.md section 3.3 (MG-005, MG-007).
"""
from __future__ import annotations

from pathlib import Path
import sys
import threading
import unittest

GATEWAY_PARENT = Path(__file__).resolve().parents[2]
if str(GATEWAY_PARENT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_PARENT))

from gateway import (  # noqa: E402
    Attribution,
    BudgetExceededError,
    BudgetLayer,
    BudgetPolicy,
    BudgetRefusedError,
    GatewayContext,
    GatewayMeter,
    LocalBudgetStore,
    MeteredGatewayRouter,
    ModelCallRefused,
    ModelCallRequest,
    ModelRate,
    ModelRoute,
    PriceBook,
    ProviderResponse,
    RegionalBudgetStores,
    Spend,
)

# One micro-USD per token in and out keeps the arithmetic readable (synthetic rate, not a real price).
UNIT_RATES = {"mid": ModelRate(tier="mid", input_micro_usd_per_mtok=1_000_000, output_micro_usd_per_mtok=1_000_000)}
ROUTES = {"mid": ModelRoute(tier="mid", model_id="synthetic-mid", provider="synthetic")}


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _ctx(tenant: str = "t_a", **kw) -> GatewayContext:
    base = dict(tenant_id=tenant, actor_kind="agent", actor_id="agent_x", correlation_id="corr_1", session_id="s1")
    base.update(kw)
    return GatewayContext(**base)


def _layer(kind: str, layer_id: str, cost: int | None = None, tokens: int | None = None) -> BudgetLayer:
    return BudgetLayer(kind, layer_id, BudgetPolicy(max_cost_micro_usd=cost, max_total_tokens=tokens))


def _req(inp: int = 0, out: int = 0, agent_id: str | None = None) -> ModelCallRequest:
    return ModelCallRequest(tier="mid", purpose="agent", payload={"p": 1}, agent_id=agent_id,
                            estimated_input_tokens=inp, estimated_output_tokens=out)


def _transport(inp: int, out: int, calls: list | None = None):
    def run(route, req, ctx):
        if calls is not None:
            calls.append(ctx.tenant_id)
        return ProviderResponse(output=f"ok:{ctx.tenant_id}", input_tokens=inp, output_tokens=out)
    return run


def _meter(events: list | None = None, **kw) -> GatewayMeter:
    return GatewayMeter(price_book=PriceBook(tier_rates=UNIT_RATES),
                        event_sink=events.append if events is not None else None, **kw)


class LocalStoreTests(unittest.TestCase):
    def test_reservation_is_all_layers_or_none(self) -> None:
        store = LocalBudgetStore()
        tenant = _layer("tenant", "t_a", cost=1000)
        with self.assertRaises(BudgetRefusedError) as err:
            store.reserve("t_a", (tenant, _layer("session", "s1", cost=100)), cost_micro_usd=150, tokens=0,
                          attribution=Attribution(), ttl_s=None)
        self.assertEqual((err.exception.reason, err.exception.scope), ("exceeded", "session"))
        # Nothing was held on the tenant layer: the whole tenant cap is still reservable.
        store.reserve("t_a", (tenant, _layer("session", "s2", cost=5000)), cost_micro_usd=1000, tokens=0,
                      attribution=Attribution(), ttl_s=None)

    def test_concurrent_reservations_cannot_jointly_cross_a_cap(self) -> None:
        store = LocalBudgetStore()
        layers = (_layer("tenant", "t_a", cost=100),)
        ok: list[str] = []
        lock = threading.Lock()

        def worker() -> None:
            try:
                h = store.reserve("t_a", layers, cost_micro_usd=10, tokens=0, attribution=Attribution(), ttl_s=None)
            except BudgetRefusedError:
                return
            with lock:
                ok.append(h.hold_id)

        threads = [threading.Thread(target=worker) for _ in range(50)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(ok), 10)

    def test_ttl_sweep_releases_an_open_hold_exactly_once(self) -> None:
        clock = FakeClock()
        store = LocalBudgetStore(clock=clock)
        layers = (_layer("tenant", "t_a", cost=100),)
        hold = store.reserve("t_a", layers, cost_micro_usd=100, tokens=0, attribution=Attribution(), ttl_s=30)
        with self.assertRaises(BudgetRefusedError):
            store.reserve("t_a", layers, cost_micro_usd=1, tokens=0, attribution=Attribution(), ttl_s=30)
        clock.now += 29
        self.assertEqual(store.sweep(), ())
        clock.now += 1
        self.assertEqual(store.sweep(), (hold.hold_id,))
        self.assertFalse(store.release(hold.hold_id))  # already ended
        store.reserve("t_a", layers, cost_micro_usd=100, tokens=0, attribution=Attribution(), ttl_s=30)

    def test_commit_past_ttl_is_late_without_an_explicit_sweep(self) -> None:
        clock = FakeClock()
        store = LocalBudgetStore(clock=clock)
        hold = store.reserve("t_a", (_layer("tenant", "t_a", cost=100),), cost_micro_usd=10, tokens=0,
                             attribution=Attribution(), ttl_s=30)
        clock.now += 30
        outcome = store.commit(hold.hold_id, cost_micro_usd=10, tokens=0)
        self.assertTrue(outcome.late)
        self.assertEqual(outcome.overrun_cost_micro_usd, 10)

    def test_each_hold_ends_once(self) -> None:
        store = LocalBudgetStore()
        hold = store.reserve("t_a", (_layer("tenant", "t_a", cost=100),), cost_micro_usd=10, tokens=0,
                             attribution=Attribution(), ttl_s=None)
        store.commit(hold.hold_id, cost_micro_usd=10, tokens=0)
        with self.assertRaises(ValueError):
            store.commit(hold.hold_id, cost_micro_usd=10, tokens=0)
        self.assertFalse(store.release(hold.hold_id))

    def test_overrun_refuses_only_layers_over_their_cap(self) -> None:
        store = LocalBudgetStore()
        tenant = _layer("tenant", "t_a", cost=1000)
        hold = store.reserve("t_a", (tenant, _layer("session", "s1", cost=100)), cost_micro_usd=50, tokens=0,
                             attribution=Attribution(), ttl_s=None)
        outcome = store.commit(hold.hold_id, cost_micro_usd=180, tokens=0)
        self.assertEqual((outcome.overrun_cost_micro_usd, [a.kind for a in outcome.alerts]), (130, ["overrun"]))
        with self.assertRaises(BudgetRefusedError) as err:
            store.reserve("t_a", (tenant, _layer("session", "s1", cost=100)), cost_micro_usd=0, tokens=0,
                          attribution=Attribution(), ttl_s=None)
        self.assertEqual(err.exception.scope, "session")
        store.reserve("t_a", (tenant, _layer("session", "s2", cost=100)), cost_micro_usd=10, tokens=0,
                      attribution=Attribution(), ttl_s=None)

    def test_one_tenants_platform_overrun_never_blocks_another_tenant(self) -> None:
        store = LocalBudgetStore()
        platform = _layer("platform", "platform", cost=1000)
        hold = store.reserve("t_a", (platform,), cost_micro_usd=500, tokens=0, attribution=Attribution(), ttl_s=None)
        outcome = store.commit(hold.hold_id, cost_micro_usd=1500, tokens=0)  # platform now at 1500 > 1000
        self.assertEqual([a.kind for a in outcome.alerts], ["overrun", "platform_over_cap"])
        with self.assertRaises(BudgetRefusedError):
            store.reserve("t_a", (platform,), cost_micro_usd=1, tokens=0, attribution=Attribution(), ttl_s=None)
        # t_b is judged on total spend minus t_a's overrun (1000 overrun): 500 spent, 500 free.
        h_b = store.reserve("t_b", (platform,), cost_micro_usd=500, tokens=0, attribution=Attribution(), ttl_s=None)
        second = store.commit(h_b.hold_id, cost_micro_usd=500, tokens=0)
        self.assertEqual(second.alerts, ())
        with self.assertRaises(BudgetRefusedError):
            store.reserve("t_b", (platform,), cost_micro_usd=1, tokens=0, attribution=Attribution(), ttl_s=None)
        self.assertEqual([a.kind for a in store.alerts].count("platform_over_cap"), 1)

    def test_layers_below_platform_are_keyed_by_tenant(self) -> None:
        store = LocalBudgetStore()
        for tenant in ("t_a", "t_b"):
            store.reserve(tenant, (_layer("session", "same_session", cost=100), _layer("run", "same_run", cost=100)),
                          cost_micro_usd=100, tokens=0, attribution=Attribution(), ttl_s=None)


class RouterBudgetTests(unittest.TestCase):
    def test_store_unreachable_refuses_before_dispatch(self) -> None:
        class DownStore(LocalBudgetStore):
            def reserve(self, *a, **kw):
                raise ConnectionError("store down")

        calls: list = []
        router = MeteredGatewayRouter(meter=_meter(), routes=ROUTES, transport=_transport(1, 1, calls),
                                      budget_stores=RegionalBudgetStores({"r1": DownStore()}, lambda t: "r1"),
                                      hold_ttl_s=60)
        with self.assertRaises(BudgetExceededError) as err:  # the Operate port's existing catch still matches
            router.execute(_ctx(), _req(1, 1))
        self.assertEqual((err.exception.code, err.exception.reason), ("budget_refused", "meter_unavailable"))
        self.assertTrue(err.exception.reservation_released)
        self.assertEqual(calls, [])

    def test_failed_commit_withholds_content_and_refuses_later_calls(self) -> None:
        class CommitFails(LocalBudgetStore):
            fail = True

            def commit(self, hold_id, **kw):
                if self.fail:
                    raise ConnectionError("write lost")
                return super().commit(hold_id, **kw)

        events: list = []
        calls: list = []
        store = CommitFails()
        router = MeteredGatewayRouter(meter=_meter(events), routes=ROUTES, transport=_transport(5, 5, calls),
                                      budget_stores=RegionalBudgetStores({"r1": store}, lambda t: "r1"),
                                      hold_ttl_s=60)
        with self.assertRaises(BudgetRefusedError) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertEqual(err.exception.reason, "meter_unavailable")
        self.assertFalse(err.exception.reservation_released)
        self.assertEqual(events, [])
        with self.assertRaises(BudgetRefusedError):
            router.execute(_ctx(), _req(5, 5))
        self.assertEqual(len(calls), 1)  # the second call never reached the transport
        store.fail = False
        router.clear_store_failure(store)
        self.assertEqual(router.execute(_ctx(), _req(5, 5)).output, "ok:t_a")

    def test_missing_region_store_refuses(self) -> None:
        calls: list = []

        def lookup_fails(tenant_id: str) -> str:
            raise LookupError("registry down")

        for region_of in (lambda t: "r2", lambda t: None, lookup_fails):
            router = MeteredGatewayRouter(meter=_meter(), routes=ROUTES, transport=_transport(1, 1, calls),
                                          budget_stores=RegionalBudgetStores({"r1": LocalBudgetStore()}, region_of),
                                          hold_ttl_s=60)
            with self.assertRaises(BudgetRefusedError) as err:
                router.execute(_ctx(), _req(1, 1))
            self.assertEqual(err.exception.reason, "meter_unavailable")
        self.assertEqual(calls, [])

    def test_regional_store_needs_a_ttl_that_covers_the_attempt_timeout(self) -> None:
        stores = RegionalBudgetStores({"r1": LocalBudgetStore()}, lambda t: "r1")
        with self.assertRaises(ValueError):
            MeteredGatewayRouter(meter=_meter(), routes=ROUTES, transport=_transport(1, 1), budget_stores=stores)
        with self.assertRaises(ValueError):
            MeteredGatewayRouter(meter=_meter(), routes=ROUTES, transport=_transport(1, 1), budget_stores=stores,
                                 hold_ttl_s=20, max_attempt_timeout_s=10, ttl_margin_s=0)
        MeteredGatewayRouter(meter=_meter(), routes=ROUTES, transport=_transport(1, 1), budget_stores=stores,
                             hold_ttl_s=35, max_attempt_timeout_s=10, ttl_margin_s=5)

    def test_reply_after_ttl_release_is_committed_once_alerted_and_discarded(self) -> None:
        clock = FakeClock()
        store = LocalBudgetStore(clock=clock)
        events: list = []
        alerts: list = []

        def slow(route, req, ctx):
            clock.now += 61
            store.sweep()  # the sweeper releases the hold while the call is still out
            return ProviderResponse(output="late secret", input_tokens=30, output_tokens=20)

        meter = _meter(events)
        meter.set_tenant_budget("t_a", BudgetPolicy(max_cost_micro_usd=1000))
        router = MeteredGatewayRouter(meter=meter, routes=ROUTES, transport=slow,
                                      budget_stores=RegionalBudgetStores({"r1": store}, lambda t: "r1"),
                                      hold_ttl_s=60, alert_sink=alerts.append)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(30, 20))
        self.assertEqual((err.exception.code, err.exception.reason), ("model_unavailable", "chain_exhausted"))
        self.assertFalse(err.exception.reservation_released)
        self.assertNotIn("late secret", str(err.exception))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["data"]["cost_micro_usd"], 50)
        self.assertEqual([(a.kind, a.late, a.overrun_cost_micro_usd) for a in alerts], [("overrun", True, 50)])

    def test_attribution_per_agent_and_grant_comes_from_the_verified_context(self) -> None:
        events: list = []
        store = LocalBudgetStore()
        router = MeteredGatewayRouter(meter=_meter(events), routes=ROUTES, transport=_transport(7, 3),
                                      budget_stores=RegionalBudgetStores({"r1": store}, lambda t: "r1"),
                                      hold_ttl_s=60)
        ctx_g1 = _ctx(agent_id="agent_sales", grant_id="grant_1", run_id="run_1")
        router.execute(ctx_g1, _req(7, 3, agent_id="agent_spoofed"))  # the body's agent id is not used
        router.execute(ctx_g1, _req(7, 3))
        router.execute(_ctx(agent_id="agent_sales", grant_id="grant_2", run_id="run_2"), _req(7, 3))
        router.execute(_ctx(agent_id="agent_buy", grant_id="grant_3", run_id="run_3"), _req(7, 3))
        summary = store.attribution("t_a")
        self.assertEqual(summary.committed_by_agent, {"agent_sales": Spend(30, 30), "agent_buy": Spend(10, 10)})
        self.assertEqual(summary.committed_by_grant,
                         {"grant_1": Spend(20, 20), "grant_2": Spend(10, 10), "grant_3": Spend(10, 10)})
        self.assertEqual(summary.held_by_agent, {"agent_sales": Spend(0, 0), "agent_buy": Spend(0, 0)})
        self.assertEqual(events[0]["data"]["agent_id"], "agent_sales")
        self.assertEqual(store.attribution("t_b").committed_by_agent, {})

    def test_grant_layer_caps_and_binding(self) -> None:
        meter = _meter(required_layers=frozenset({"grant"}))
        meter.set_grant_budget("t_a", "grant_1", BudgetPolicy(max_cost_micro_usd=15))
        meter.set_grant_budget("t_a", "grant_2", BudgetPolicy(max_cost_micro_usd=100))
        calls: list = []
        router = MeteredGatewayRouter(meter=meter, routes=ROUTES, transport=_transport(5, 5, calls))
        with self.assertRaises(BudgetRefusedError) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertEqual(err.exception.reason, "layer_unbound")
        with self.assertRaises(BudgetRefusedError) as err:
            router.execute(_ctx(grant_id="grant_unknown"), _req(5, 5))
        self.assertEqual(err.exception.reason, "policy_missing")
        router.execute(_ctx(grant_id="grant_1"), _req(5, 5))
        with self.assertRaises(BudgetRefusedError) as err:
            router.execute(_ctx(grant_id="grant_1"), _req(5, 5))
        self.assertEqual((err.exception.reason, err.exception.scope), ("exceeded", "grant"))
        router.execute(_ctx(grant_id="grant_2"), _req(5, 5))
        self.assertEqual(len(calls), 2)

    def test_one_tenants_overrun_never_blocks_other_tenants_through_the_router(self) -> None:
        meter = _meter()
        meter.set_platform_budget(BudgetPolicy(max_cost_micro_usd=100))
        router = MeteredGatewayRouter(meter=meter, routes=ROUTES, transport=_transport(150, 0))
        router.execute(_ctx("t_a"), _req(10, 0))  # held 10, actual 150: platform at 150 > 100
        with self.assertRaises(BudgetRefusedError):
            router.execute(_ctx("t_a"), _req(10, 0))
        # t_b is judged without t_a's overrun (140): 10 spent of 100, so it passes.
        self.assertEqual(router.execute(_ctx("t_b"), _req(10, 0)).output, "ok:t_b")

    def test_routers_sharing_a_meter_share_its_caps(self) -> None:
        meter = _meter()
        meter.set_tenant_budget("t_a", BudgetPolicy(max_cost_micro_usd=100))
        router_a = MeteredGatewayRouter(meter=meter, routes=ROUTES, transport=_transport(40, 40))
        router_b = MeteredGatewayRouter(meter=meter, routes=ROUTES, transport=_transport(15, 15))
        router_a.execute(_ctx(), _req(40, 40))
        with self.assertRaises(BudgetRefusedError):
            router_b.execute(_ctx(), _req(15, 15))

    def test_late_reply_without_a_sweeper_is_still_discarded(self) -> None:
        clock = FakeClock()
        store = LocalBudgetStore(clock=clock)
        events: list = []

        def slow(route, req, ctx):
            clock.now += 61  # nobody sweeps while the call runs
            return ProviderResponse(output="late secret", input_tokens=5, output_tokens=5)

        router = MeteredGatewayRouter(meter=_meter(events), routes=ROUTES, transport=slow,
                                      budget_stores=RegionalBudgetStores({"r1": store}, lambda t: "r1"),
                                      hold_ttl_s=60)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertFalse(err.exception.reservation_released)
        self.assertEqual(len(events), 1)

    def test_unusable_response_after_dispatch_charges_the_hold_once(self) -> None:
        store = LocalBudgetStore()
        events: list = []

        def malformed(route, req, ctx):  # cached above input fails usage validation after dispatch
            return ProviderResponse(output="x", input_tokens=1, output_tokens=1, cached_tokens=5)

        router = MeteredGatewayRouter(meter=_meter(events), routes=ROUTES, transport=malformed,
                                      budget_stores=RegionalBudgetStores({"r1": store}, lambda t: "r1"),
                                      hold_ttl_s=60)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(agent_id="agent_x"), _req(6, 4))
        self.assertEqual((err.exception.code, err.exception.reservation_released), ("model_unavailable", False))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["data"]["cost_micro_usd"], 10)
        summary = store.attribution("t_a")
        self.assertEqual(summary.committed_by_agent, {"agent_x": Spend(10, 10)})
        self.assertEqual(summary.held_by_agent, {"agent_x": Spend(0, 0)})

    def test_transport_error_releases_the_hold(self) -> None:
        store = LocalBudgetStore()
        meter = _meter()
        meter.set_tenant_budget("t_a", BudgetPolicy(max_cost_micro_usd=10))

        def boom(route, req, ctx):
            raise ConnectionError("refused before send")

        router = MeteredGatewayRouter(meter=meter, routes=ROUTES, transport=boom,
                                      budget_stores=RegionalBudgetStores({"r1": store}, lambda t: "r1"),
                                      hold_ttl_s=60)
        with self.assertRaises(ConnectionError):
            router.execute(_ctx(), _req(5, 5))
        store.reserve("t_a", meter.budget_layers(_ctx()), cost_micro_usd=10, tokens=0, attribution=Attribution(),
                      ttl_s=None)


if __name__ == "__main__":
    unittest.main()
