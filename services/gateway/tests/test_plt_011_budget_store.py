"""PLT-011: budget store port, local store, reserve/commit/release in the router, attribution, regional selection.

Contract: contracts/model-call.md section 6; design: docs/architecture/model-gateway.md section 3.3 (MG-005, MG-007).
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import dataclasses
from pathlib import Path
import sys
import threading
import time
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
    BudgetStoreUnavailable,
    DEFAULT_ASSUMED_RATES,
    GatewayContext,
    GatewayMeter,
    HoldNotFound,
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
    Spend,
)

# One micro-USD per token in and out keeps the arithmetic readable (synthetic rate, not a real price).
UNIT_RATES = {"mid": ModelRate(tier="mid", input_micro_usd_per_mtok=1_000_000, output_micro_usd_per_mtok=1_000_000),
              "code": DEFAULT_ASSUMED_RATES["code"]}
ROUTES = {"mid": ModelRoute(tier="mid", model_id="synthetic-mid", provider="synthetic"),
          "code": ModelRoute(tier="code", model_id="synthetic-code", provider="synthetic")}
BIG = BudgetPolicy(max_cost_micro_usd=10**9)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


from gateway.ulid import UlidGenerator  # noqa: E402


def estimate_event(hold, input_tokens: int | None = None) -> dict:
    """The usage event a mark keeps for a crash charge of `hold` (migration 0010): the hold's estimate, marked."""
    inp = hold.tokens // 2 if input_tokens is None else input_tokens
    return {"event_id": UlidGenerator().generate(), "type": "meter.ai_usage", "schema_version": 1,
            "occurred_at": "2027-01-01T00:00:00.000Z", "recorded_at": "2027-01-01T00:00:00.000Z",
            "tenant_id": hold.tenant_id, "actor": {"kind": "user", "id": "u_1", "role_ids": [], "on_behalf_of": None},
            "source": {"service": "gateway"}, "correlation_id": "corr_1", "causation_id": None, "subject": None,
            "data": {"model_id": "model_mid", "tier": "mid", "input_tokens": inp, "output_tokens": hold.tokens - inp,
                     "cached_tokens": 0, "cost_micro_usd": hold.cost_micro_usd, "purpose": "chat", "agent_id": None,
                     "estimate": True, "hold_id": hold.hold_id},
            "data_class": "operational", "trace": {"model_id": "model_mid"}}


def mark(store, hold, tenant: str | None = None) -> None:
    """Mark `hold` sent with the event its crash charge owes, as the router does."""
    store.mark_sent(hold.hold_id, tenant_id=tenant or hold.tenant_id, event=estimate_event(hold))


def _ctx(tenant: str = "t_a", **kw) -> GatewayContext:
    base = dict(tenant_id=tenant, actor_kind="agent", actor_id="agent_x", correlation_id="corr_1", session_id="s1")
    base.update(kw)
    return GatewayContext(**base)


def _layer(kind: str, layer_id: str, cost: int | None = None, tokens: int | None = None) -> BudgetLayer:
    return BudgetLayer(kind, layer_id, BudgetPolicy(max_cost_micro_usd=cost, max_total_tokens=tokens))


def _req(inp: int = 0, out: int = 0, agent_id: str | None = None) -> ModelCallRequest:
    # An empty payload has a zero byte bound (slice 2), so the hold stays the caller's estimate in these tests.
    return ModelCallRequest(tier="mid", purpose="agent", payload="", agent_id=agent_id,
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


def _regional_meter(events: list | None = None, **kw) -> GatewayMeter:
    """A meter as a regional deployment needs it: platform and tenant layers required, each with a policy."""
    kw.setdefault("default_budget", BIG)
    meter = _meter([] if events is None else events, required_layers=frozenset({"platform", "tenant"}), **kw)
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


def _regional(meter: GatewayMeter, store, transport, *, region_of=lambda t: "r1", alerts: list | None = None,
              **kw) -> MeteredGatewayRouter:
    return _AutoCallerRouter(meter=meter, routes=ROUTES, transport=transport,
                             budget_stores=RegionalBudgetStores({"r1": store}, region_of), hold_ttl_s=60,
                             max_attempt_timeout_s=10, input_framing_tokens=0,
                             alert_sink=alerts.append if alerts is not None else (lambda alert: None), **kw)


class StoreHooks:
    """The only store-specific part of the port tests. `test_plt_011_postgres.py` overrides these three and runs every
    test below that calls `self.store(...)` against PostgreSQL too."""

    def store(self, **kw):
        return LocalBudgetStore(**kw)

    def totals(self, store, layer_key: tuple[str, ...]) -> tuple[list[int], list[int]]:
        st = store._layers[layer_key]
        return st.spent, st.held

    def open_holds(self, store) -> int:
        return sum(hs.state == "open" for hs in store._holds.values())


class LocalStoreTests(StoreHooks, unittest.TestCase):
    def test_reservation_is_all_layers_or_none(self) -> None:
        store = self.store()
        tenant = _layer("tenant", "t_a", cost=1000)
        with self.assertRaises(BudgetRefusedError) as err:
            store.reserve("t_a", (tenant, _layer("session", "s1", cost=100)), cost_micro_usd=150, tokens=0,
                          attribution=Attribution(), ttl_s=None)
        self.assertEqual((err.exception.reason, err.exception.scope), ("exceeded", "session"))
        # Nothing was held on the tenant layer: the whole tenant cap is still reservable.
        store.reserve("t_a", (tenant, _layer("session", "s2", cost=5000)), cost_micro_usd=1000, tokens=0,
                      attribution=Attribution(), ttl_s=None)

    def test_concurrent_reservations_cannot_jointly_cross_a_cap(self) -> None:
        store = self.store()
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
        store = self.store(clock=clock)
        layers = (_layer("tenant", "t_a", cost=100),)
        hold = store.reserve("t_a", layers, cost_micro_usd=100, tokens=0, attribution=Attribution(), ttl_s=30)
        with self.assertRaises(BudgetRefusedError):
            store.reserve("t_a", layers, cost_micro_usd=1, tokens=0, attribution=Attribution(), ttl_s=30)
        clock.now += 29
        self.assertEqual(store.sweep(), ())
        clock.now += 1
        self.assertEqual(store.sweep(), (hold.hold_id,))
        self.assertFalse(store.release(hold.hold_id, tenant_id="t_a"))  # already ended
        store.reserve("t_a", layers, cost_micro_usd=100, tokens=0, attribution=Attribution(), ttl_s=30)

    def test_commit_past_ttl_is_late_without_an_explicit_sweep(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock)
        hold = store.reserve("t_a", (_layer("tenant", "t_a", cost=100),), cost_micro_usd=10, tokens=0,
                             attribution=Attribution(), ttl_s=30)
        clock.now += 30
        outcome = store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=10, tokens=0)
        self.assertTrue(outcome.late)
        self.assertEqual(outcome.overrun_cost_micro_usd, 10)

    def test_each_hold_ends_once(self) -> None:
        store = self.store()
        hold = store.reserve("t_a", (_layer("tenant", "t_a", cost=100),), cost_micro_usd=10, tokens=0,
                             attribution=Attribution(), ttl_s=None)
        store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=10, tokens=0)
        with self.assertRaises(ValueError):
            store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=10, tokens=0)
        self.assertFalse(store.release(hold.hold_id, tenant_id="t_a"))

    def test_overrun_refuses_only_layers_over_their_cap(self) -> None:
        store = self.store()
        tenant = _layer("tenant", "t_a", cost=1000)
        hold = store.reserve("t_a", (tenant, _layer("session", "s1", cost=100)), cost_micro_usd=50, tokens=0,
                             attribution=Attribution(), ttl_s=None)
        outcome = store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=180, tokens=0)
        self.assertEqual((outcome.overrun_cost_micro_usd, [a.kind for a in outcome.alerts]), (130, ["overrun"]))
        with self.assertRaises(BudgetRefusedError) as err:
            store.reserve("t_a", (tenant, _layer("session", "s1", cost=100)), cost_micro_usd=0, tokens=0,
                          attribution=Attribution(), ttl_s=None)
        self.assertEqual(err.exception.scope, "session")
        store.reserve("t_a", (tenant, _layer("session", "s2", cost=100)), cost_micro_usd=10, tokens=0,
                      attribution=Attribution(), ttl_s=None)

    def test_one_tenants_platform_overrun_never_blocks_another_tenant(self) -> None:
        store = self.store()
        platform = _layer("platform", "platform", cost=1000)
        hold = store.reserve("t_a", (platform,), cost_micro_usd=500, tokens=0, attribution=Attribution(), ttl_s=None)
        # platform now at 1500 > 1000
        outcome = store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=1500, tokens=0)
        self.assertEqual([a.kind for a in outcome.alerts], ["overrun", "platform_over_cap"])
        with self.assertRaises(BudgetRefusedError):
            store.reserve("t_a", (platform,), cost_micro_usd=1, tokens=0, attribution=Attribution(), ttl_s=None)
        # t_b is judged on total spend minus t_a's overrun (1000 overrun): 500 spent, 500 free.
        h_b = store.reserve("t_b", (platform,), cost_micro_usd=500, tokens=0, attribution=Attribution(), ttl_s=None)
        second = store.commit(h_b.hold_id, tenant_id="t_b", cost_micro_usd=500, tokens=0)
        self.assertEqual(second.alerts, ())
        with self.assertRaises(BudgetRefusedError):
            store.reserve("t_b", (platform,), cost_micro_usd=1, tokens=0, attribution=Attribution(), ttl_s=None)
        self.assertEqual([a.kind for a in store.alerts].count("platform_over_cap"), 1)

    def test_layers_below_platform_are_keyed_by_tenant(self) -> None:
        store = self.store()
        for tenant in ("t_a", "t_b"):
            store.reserve(tenant, (_layer("session", "same_session", cost=100), _layer("run", "same_run", cost=100)),
                          cost_micro_usd=100, tokens=0, attribution=Attribution(), ttl_s=None)

    def test_amounts_must_be_whole_numbers(self) -> None:
        store = self.store()
        layers = (_layer("tenant", "t_a", cost=100),)
        hold = store.reserve("t_a", layers, cost_micro_usd=10, tokens=0, attribution=Attribution(), ttl_s=30)
        for cost, tokens in ((1.5, 0), (0, 1.5), (True, 0), (-1, 0), (0, -1), ("1", 0)):
            with self.subTest(cost=cost, tokens=tokens):
                for call in (
                    lambda: store.reserve("t_a", layers, cost_micro_usd=cost, tokens=tokens,
                                          attribution=Attribution(), ttl_s=30),
                    lambda: store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=cost, tokens=tokens),
                    lambda: store.charge_unreserved("t_a", layers, cost_micro_usd=cost, tokens=tokens,
                                                    attribution=Attribution())):
                    with self.assertRaises(ValueError):
                        call()
        self.assertEqual(self.totals(store, ("tenant", "t_a", "t_a")), ([0, 0], [10, 0]))


class RouterBudgetTests(StoreHooks, unittest.TestCase):
    def test_store_unreachable_refuses_before_dispatch(self) -> None:
        class DownStore(LocalBudgetStore):
            def reserve(self, *a, **kw):
                raise ConnectionError("store down")

        calls: list = []
        router = _regional(_regional_meter(), DownStore(), _transport(1, 1, calls))
        with self.assertRaises(BudgetExceededError) as err:  # the Operate port's existing catch still matches
            router.execute(_ctx(), _req(1, 1))
        self.assertEqual((err.exception.code, err.exception.reason), ("budget_refused", "meter_unavailable"))
        self.assertTrue(err.exception.reservation_released)
        self.assertEqual(calls, [])

    def test_failed_commit_withholds_content_and_refuses_later_calls(self) -> None:
        class CommitFails(LocalBudgetStore):
            fail = True

            def commit(self, hold_id, **kw):
                if self.fail and kw["tenant_id"] == "t_a":
                    raise ConnectionError("write lost")
                return super().commit(hold_id, **kw)

        events: list = []
        calls: list = []
        store = CommitFails()
        meter = _regional_meter(events)
        router = _regional(meter, store, _transport(5, 5, calls))
        other_router = _regional(meter, store, _transport(5, 5, calls))  # the latch is the store's, per tenant
        with self.assertRaises(BudgetRefusedError) as err:
            router.execute(_ctx(), _req(5, 5), call_id="call_1")
        self.assertEqual(err.exception.reason, "meter_unavailable")
        self.assertFalse(err.exception.reservation_released)
        self.assertEqual(len(events), 1)  # slice B: the cost is real, so its event is written at once
        for r in (router, other_router):
            with self.assertRaises(BudgetRefusedError):  # the replay at reservation fails too: still refused
                r.execute(_ctx(), _req(5, 5))
        self.assertEqual(len(calls), 1)  # neither later call reached the transport
        self.assertEqual(other_router.execute(_ctx("t_b"), _req(5, 5)).output, "ok:t_b")  # another tenant goes on
        (unsettled,) = other_router.unsettled_charges(store, "t_a")
        self.assertEqual((unsettled.stage, unsettled.tenant_id, unsettled.cost_micro_usd, unsettled.tokens,
                          unsettled.call_id, unsettled.event_due), ("commit", "t_a", 10, 10, "call_1", False))
        self.assertTrue(unsettled.hold_id and unsettled.charge_id.startswith("op_"))
        self.assertEqual(other_router.unsettled_charges(store, "t_b"), ())
        store.fail = False
        self.assertEqual(other_router.execute(_ctx(), _req(5, 5)).output, "ok:t_a")  # settled once, then served
        self.assertEqual(self.totals(store, ("tenant", "t_a", "t_a"))[0], [20, 20])
        self.assertEqual(len(events), 3)

    def test_missing_region_store_refuses(self) -> None:
        calls: list = []

        def lookup_fails(tenant_id: str) -> str:
            raise LookupError("registry down")

        for region_of in (lambda t: "r2", lambda t: None, lookup_fails):
            router = _regional(_regional_meter(), self.store(), _transport(1, 1, calls), region_of=region_of)
            with self.assertRaises(BudgetRefusedError) as err:
                router.execute(_ctx(), _req(1, 1))
            self.assertEqual(err.exception.reason, "meter_unavailable")
        self.assertEqual(calls, [])

    def test_regional_store_needs_a_ttl_that_covers_the_attempt_timeout(self) -> None:
        stores = RegionalBudgetStores({"r1": self.store()}, lambda t: "r1")
        ok = dict(meter=_regional_meter(), routes=ROUTES, transport=_transport(1, 1), budget_stores=stores,
                  hold_ttl_s=35, max_attempt_timeout_s=10, ttl_margin_s=5, alert_sink=lambda alert: None,
                  input_framing_tokens=0)
        for missing in ("hold_ttl_s", "max_attempt_timeout_s", "alert_sink"):  # L5, M5: no silent default
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                MeteredGatewayRouter(**{k: v for k, v in ok.items() if k != missing})
        sinkless = _regional_meter()
        sinkless._event_sink = None
        with self.assertRaises(ValueError):  # fix round 1 of #988: it would acknowledge events nobody sent
            MeteredGatewayRouter(**{**ok, "meter": sinkless})
        with self.assertRaises(ValueError):
            MeteredGatewayRouter(**{**ok, "hold_ttl_s": 20, "ttl_margin_s": 0})
        with self.assertRaises(ValueError):  # M3: platform and tenant must be required layers
            MeteredGatewayRouter(**{**ok, "meter": _meter()})
        MeteredGatewayRouter(**ok)

    def test_reply_after_ttl_release_is_committed_once_alerted_and_discarded(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock)
        events: list = []
        alerts: list = []

        def slow(route, req, ctx):
            clock.now += 61
            store.sweep()  # the sweeper charges the sent hold its estimate while the call is still out (Q-923)
            return ProviderResponse(output="late secret", input_tokens=30, output_tokens=20)

        meter = _regional_meter(events)
        meter.set_tenant_budget("t_a", BudgetPolicy(max_cost_micro_usd=1000))
        router = _regional(meter, store, slow, alerts=alerts)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(30, 20))
        self.assertEqual((err.exception.code, err.exception.reason), ("model_unavailable", "chain_exhausted"))
        self.assertFalse(err.exception.reservation_released)
        self.assertNotIn("late secret", str(err.exception))
        # The reply's own event (the real cost, no mark), then the crash charge's event (the estimate, marked): both
        # name the hold, so a consumer counts the real one (contract 4 0.13.0).
        self.assertEqual([(e["data"]["cost_micro_usd"], e["data"].get("estimate")) for e in events],
                         [(50, None), (50, True)])
        self.assertEqual(len({e["data"]["hold_id"] for e in events}), 1)
        # Option A of Q-923: the estimate (50) was charged, so the reply corrects it, never adds to it. The late reply
        # is still alerted, with no overrun (contract 6.3 as it reads before Eldon's change: 50). The crash charge owed
        # its own alert (migration 0006), unclaimed, so this call sends it after its own: the estimate it charged.
        self.assertEqual([(a.kind, a.late, a.overrun_cost_micro_usd) for a in alerts],
                         [("overrun", True, 0), ("estimate_charged", True, 50)])
        self.assertEqual(self.totals(store, ("tenant", "t_a", "t_a"))[0], [50, 50])

    def test_attribution_per_agent_and_grant_comes_from_the_verified_context(self) -> None:
        events: list = []
        store = self.store()
        router = _regional(_regional_meter(events), store, _transport(7, 3))
        ctx_g1 = _ctx(agent_id="agent_sales", grant_id="grant_1", run_id="run_1")
        # A body agent id must match the run token (slice 2: a different one is caller_mismatch); ids still come
        # from the verified context.
        router.execute(ctx_g1, _req(7, 3, agent_id="agent_sales"))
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
        router.execute(_ctx("t_a"), _req(10, 1))  # held 11, actual 150: platform at 150 > 100
        with self.assertRaises(BudgetRefusedError):
            router.execute(_ctx("t_a"), _req(10, 1))
        # t_b is judged without t_a's overrun (139): 11 spent of 100, so it passes.
        self.assertEqual(router.execute(_ctx("t_b"), _req(10, 1)).output, "ok:t_b")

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
        store = self.store(clock=clock)
        events: list = []

        def slow(route, req, ctx):
            clock.now += 61  # nobody sweeps while the call runs
            return ProviderResponse(output="late secret", input_tokens=5, output_tokens=5)

        router = _regional(_regional_meter(events), store, slow)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertFalse(err.exception.reservation_released)
        self.assertEqual(len(events), 1)

    def test_unusable_response_after_dispatch_charges_the_hold_once(self) -> None:
        store = self.store()
        events: list = []

        def malformed(route, req, ctx):  # cached above input fails usage validation after dispatch
            return ProviderResponse(output="x", input_tokens=1, output_tokens=1, cached_tokens=5)

        router = _regional(_regional_meter(events), store, malformed)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(agent_id="agent_x"), _req(6, 4))
        self.assertEqual((err.exception.code, err.exception.reservation_released), ("model_unavailable", False))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["data"]["cost_micro_usd"], 10)
        summary = store.attribution("t_a")
        self.assertEqual(summary.committed_by_agent, {"agent_x": Spend(10, 10)})
        self.assertEqual(summary.held_by_agent, {"agent_x": Spend(0, 0)})

    def test_provider_not_reached_releases_the_hold(self) -> None:
        store = self.store()
        meter = _regional_meter()
        meter.set_tenant_budget("t_a", BudgetPolicy(max_cost_micro_usd=10))

        def boom(route, req, ctx):
            raise ProviderNotReached("refused before send")

        router = _regional(meter, store, boom)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertEqual((err.exception.code, err.exception.reservation_released), ("model_unavailable", True))
        store.reserve("t_a", meter.budget_layers(_ctx()), cost_micro_usd=10, tokens=0, attribution=Attribution(),
                      ttl_s=None)


class _SlowCap:
    """Duck-typed policy whose cap read yields, so a check-then-hold without the store lock interleaves."""

    max_total_tokens = None

    def __init__(self, cap: int) -> None:
        self._cap = cap

    @property
    def max_cost_micro_usd(self) -> int:
        time.sleep(0.002)
        return self._cap


class FixRound1StoreTests(StoreHooks, unittest.TestCase):
    """Security review round 1 on PR 732: store-level findings (M6, L1, L2)."""

    def test_the_store_lock_stops_concurrent_reservations_crossing_a_cap(self) -> None:
        store = self.store()
        layers = (BudgetLayer("tenant", "t_a", _SlowCap(100)),)
        ok: list[str] = []

        def worker() -> None:
            try:
                ok.append(store.reserve("t_a", layers, cost_micro_usd=10, tokens=0, attribution=Attribution(),
                                        ttl_s=None).hold_id)
            except BudgetRefusedError:
                pass

        threads = [threading.Thread(target=worker) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(ok), 10)

    def test_reserve_sweeps_expired_holds_itself(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock)
        layers = (_layer("tenant", "t_a", cost=100),)
        store.reserve("t_a", layers, cost_micro_usd=100, tokens=0, attribution=Attribution(), ttl_s=30)
        clock.now += 30  # nobody calls sweep()
        store.reserve("t_a", layers, cost_micro_usd=100, tokens=0, attribution=Attribution(), ttl_s=30)

    def test_platform_over_cap_is_alerted_once_across_overrunning_commits(self) -> None:
        store = self.store()
        platform = _layer("platform", "platform", cost=100)
        h_a = store.reserve("t_a", (platform,), cost_micro_usd=50, tokens=0, attribution=Attribution(), ttl_s=None)
        first = store.commit(h_a.hold_id, tenant_id="t_a", cost_micro_usd=150, tokens=0)
        self.assertEqual([a.kind for a in first.alerts], ["overrun", "platform_over_cap"])
        # t_b is judged on 150 - 100 (t_a's overrun) = 50, so 10 fits; its commit overruns too, while over the cap.
        h_b = store.reserve("t_b", (platform,), cost_micro_usd=10, tokens=0, attribution=Attribution(), ttl_s=None)
        second = store.commit(h_b.hold_id, tenant_id="t_b", cost_micro_usd=40, tokens=0)
        self.assertEqual([a.kind for a in second.alerts], ["overrun"])
        self.assertEqual([a.kind for a in store.alerts].count("platform_over_cap"), 1)

    def test_finished_holds_are_dropped_and_swept_holds_kept_for_a_late_commit(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock)
        layers = (_layer("tenant", "t_a", cost=10**6),)
        for _ in range(100):
            h = store.reserve("t_a", layers, cost_micro_usd=1, tokens=0, attribution=Attribution(), ttl_s=30)
            store.commit(h.hold_id, tenant_id="t_a", cost_micro_usd=1, tokens=0)
            store.release(store.reserve("t_a", layers, cost_micro_usd=1, tokens=0, attribution=Attribution(),
                                        ttl_s=30).hold_id, tenant_id="t_a")
        self.assertEqual(len(store._holds), 0)
        swept = store.reserve("t_a", layers, cost_micro_usd=1, tokens=0, attribution=Attribution(), ttl_s=30)
        clock.now += 30
        self.assertEqual(store.sweep(), (swept.hold_id,))
        self.assertTrue(store.commit(swept.hold_id, tenant_id="t_a", cost_micro_usd=1, tokens=0).late)
        self.assertEqual(len(store._holds), 0)

    def test_a_platform_refusal_carries_no_platform_totals(self) -> None:
        store = self.store()
        platform = _layer("platform", "platform", cost=1000)
        h = store.reserve("t_a", (platform,), cost_micro_usd=700, tokens=0, attribution=Attribution(), ttl_s=None)
        store.commit(h.hold_id, tenant_id="t_a", cost_micro_usd=700, tokens=0)
        with self.assertRaises(BudgetRefusedError) as err:
            store.reserve("t_b", (platform,), cost_micro_usd=400, tokens=0, attribution=Attribution(), ttl_s=None)
        e = err.exception
        self.assertEqual((e.scope, e.limit_value, e.current_value, e.projected_value), ("platform", 0, 0, 0))
        self.assertNotIn("700", str(e))


class FixRound1RouterTests(StoreHooks, unittest.TestCase):
    """Security review round 1 on PR 732: router and layer findings (H1, H2, M1 to M6, L3, L4)."""

    def test_timeout_after_send_charges_the_hold_and_meters_once(self) -> None:
        events: list = []
        calls: list = []
        meter = _meter(events)
        meter.set_tenant_budget("t_a", BudgetPolicy(max_cost_micro_usd=10))

        def timeout(route, req, ctx):
            calls.append(1)
            raise TimeoutError("no answer after send")

        router = MeteredGatewayRouter(meter=meter, routes=ROUTES, transport=timeout)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertEqual((err.exception.code, err.exception.reason, err.exception.reservation_released),
                         ("model_unavailable", "chain_exhausted", False))
        for _ in range(19):  # the reviewer's probe: 20 timeouts in a row
            with self.assertRaises(BudgetRefusedError):
                router.execute(_ctx(), _req(5, 5))
        self.assertEqual((len(calls), len(events)), (1, 1))
        self.assertEqual((events[0]["data"]["cost_micro_usd"], events[0]["data"]["input_tokens"]), (10, 5))

    def test_a_connection_error_is_not_proof_nothing_was_sent(self) -> None:
        events: list = []

        def reset(route, req, ctx):
            raise ConnectionResetError("reset after send")

        router = MeteredGatewayRouter(meter=_meter(events), routes=ROUTES, transport=reset)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertFalse(err.exception.reservation_released)
        self.assertEqual(len(events), 1)

    def test_an_interrupt_propagates_untouched_and_its_hold_ends_at_the_ttl(self) -> None:
        # Review of PR 732 at 3b630f65 (item 2): the router catches Exception only, never BaseException.
        clock = FakeClock()
        store = self.store(clock=clock)
        events: list = []

        def interrupted(route, req, ctx):
            raise KeyboardInterrupt

        router = _regional(_regional_meter(events), store, interrupted)
        with self.assertRaises(KeyboardInterrupt):
            router.execute(_ctx(), _req(5, 5))
        self.assertEqual(events, [])  # nothing metered or committed by the router
        self.assertEqual(self.open_holds(store), 1)  # still counted against the caps
        clock.now += 60
        self.assertEqual(len(store.sweep()), 1)

    def test_bad_fields_are_refused_before_anything_is_reserved_or_sent(self) -> None:
        events: list = []
        calls: list = []
        store = self.store()
        router = _regional(_regional_meter(events), store, _transport(5, 5, calls))
        bad = [
            (ModelCallRequest(tier="mid", purpose="nope", payload={}, estimated_input_tokens=5,
                              estimated_output_tokens=5), None),
            (ModelCallRequest(tier="mid", purpose="agent", payload={}, prompt_version="",
                              estimated_input_tokens=5, estimated_output_tokens=5), None),
            (ModelCallRequest(tier="mid", purpose="agent", payload={}, tool="t" * 300, estimated_input_tokens=5,
                              estimated_output_tokens=5), None),
            (ModelCallRequest(tier="mid", purpose="agent", payload={}, audit_id="", estimated_input_tokens=5,
                              estimated_output_tokens=5), None),
            (ModelCallRequest(tier="mid", purpose="agent", payload={}, agent_id="", estimated_input_tokens=5,
                              estimated_output_tokens=5), None),
            (_req(5, 5), "c" * 257),
        ]
        for request, call_id in bad:
            # #818 fix round 1: the regional router compares the required body `caller` first, so an empty body
            # `agent_id` (no run token, none in the caller) is now refused as `caller_mismatch`.
            reason = "caller_mismatch" if request.agent_id == "" else "schema"
            with self.subTest(request=request, call_id=call_id), self.assertRaises(ModelCallRefused) as err:
                router.execute(_ctx(), request, call_id=call_id)
            self.assertEqual((err.exception.code, err.exception.reason, err.exception.reservation_released),
                             ("invalid_request", reason, True))
        self.assertEqual((calls, events), ([], []))
        self.assertEqual(store.attribution("t_a").held_by_agent, {})

    def test_zero_estimates_are_refused_when_a_budget_layer_applies(self) -> None:
        calls: list = []
        meter = _meter()
        meter.set_tenant_budget("t_a", BudgetPolicy(max_cost_micro_usd=100))
        router = MeteredGatewayRouter(meter=meter, routes=ROUTES, transport=_transport(100, 100, calls))
        for inp, out in ((0, 0), (5, 0), (0, 5)):
            with self.subTest(inp=inp, out=out), self.assertRaises(ModelCallRefused) as err:
                router.execute(_ctx(), _req(inp, out))
            self.assertEqual((err.exception.code, err.exception.reservation_released), ("invalid_request", True))
        self.assertEqual(calls, [])
        # With no budget layer at all there is no cap to bypass: the PLT-025 behaviour stays.
        free = MeteredGatewayRouter(meter=_meter(), routes=ROUTES, transport=_transport(1, 1, calls))
        self.assertEqual(free.execute(_ctx(), _req(0, 0)).output, "ok:t_a")

    def test_a_code_call_that_reports_usage_counts_toward_the_caps(self) -> None:
        meter = _meter()
        meter.set_tenant_budget("t_a", BudgetPolicy(max_total_tokens=100))
        code = ModelCallRequest(tier="code", purpose="build", payload={})
        router = MeteredGatewayRouter(meter=meter, routes=ROUTES, transport=_transport(100, 50))
        router.execute(_ctx(), code)  # zero estimate: no hold, but 150 tokens reported
        with self.assertRaises(BudgetRefusedError):
            router.execute(_ctx(), _req(1, 1))
        self.assertEqual(router.execute(_ctx(), code).output, "ok:t_a")  # code calls stay available

    def test_regional_tenant_without_a_policy_is_refused(self) -> None:
        meter = _meter([], required_layers=frozenset({"platform", "tenant"}))
        meter.set_platform_budget(BIG)
        meter.set_tenant_budget("t_a", BIG)
        calls: list = []
        router = _regional(meter, self.store(), _transport(1, 1, calls))
        router.execute(_ctx("t_a"), _req(1, 1))
        with self.assertRaises(BudgetRefusedError) as err:
            router.execute(_ctx("t_b"), _req(1, 1))
        self.assertEqual((err.exception.reason, err.exception.scope), ("policy_missing", "tenant"))
        self.assertEqual(calls, ["t_a"])

    def test_grant_and_run_caps_refuse_a_context_without_the_id(self) -> None:
        for kind, setter, ctx_key in (("grant", "set_grant_budget", "grant_id"), ("run", "set_run_budget", "run_id")):
            with self.subTest(kind=kind):
                meter = _meter()  # the layer is not required: having a cap for the tenant configures it
                getattr(meter, setter)("t_a", "id_1", BudgetPolicy(max_cost_micro_usd=15))
                calls: list = []
                router = MeteredGatewayRouter(meter=meter, routes=ROUTES, transport=_transport(5, 5, calls))
                with self.assertRaises(BudgetRefusedError) as err:
                    router.execute(_ctx(), _req(5, 5))
                self.assertEqual((err.exception.reason, err.exception.scope), ("layer_unbound", kind))
                with self.assertRaises(BudgetRefusedError) as err:
                    router.execute(_ctx(**{ctx_key: "id_other"}), _req(5, 5))
                self.assertEqual(err.exception.reason, "policy_missing")
                router.execute(_ctx(**{ctx_key: "id_1"}), _req(5, 5))
                with self.assertRaises(BudgetRefusedError) as err:  # M6: the cap on this layer holds
                    router.execute(_ctx(**{ctx_key: "id_1"}), _req(5, 5))
                self.assertEqual((err.exception.reason, err.exception.scope), ("exceeded", kind))
                self.assertEqual(router.execute(_ctx("t_b"), _req(5, 5)).output, "ok:t_b")  # other tenants
                self.assertEqual(len(calls), 2)

    def test_session_layer_uses_the_verified_session_only(self) -> None:
        meter = _meter()
        meter.set_session_budget("t_a", "s_victim", BudgetPolicy(max_cost_micro_usd=15))
        router = MeteredGatewayRouter(meter=meter, routes=ROUTES, transport=_transport(5, 5))
        # No verified session: no session layer, and the body's correlation id never selects one.
        router.execute(_ctx(session_id=None, correlation_id="s_victim"), _req(5, 5))
        router.execute(_ctx(session_id="s_other"), _req(5, 5))  # a session without its own cap: opt-in (PLT-025)
        router.execute(_ctx(session_id="s_victim"), _req(5, 5))  # the victim's cap is still whole
        with self.assertRaises(BudgetRefusedError) as err:  # M6: the session cap holds
            router.execute(_ctx(session_id="s_victim"), _req(5, 5))
        self.assertEqual((err.exception.reason, err.exception.scope), ("exceeded", "session"))

    def test_with_the_event_path_out_every_paid_call_is_answered_and_its_event_sent_once_later(self) -> None:
        # Fix round 1 of #988, Eldon's answer A: 20 calls, 20 paid, 20 answered, 20 owed; each sent once when the
        # path is back; another tenant never sees or waits for them.
        down, written = [True], []

        def sink(event):
            if down[0] and event["tenant_id"] == "t_a":  # the path of t_a's events is down
                raise ConnectionError("event sink down")
            written.append(event)

        calls: list = []
        store = self.store()
        meter = GatewayMeter(price_book=PriceBook(tier_rates=UNIT_RATES), event_sink=sink,
                             default_budget=BIG, required_layers=frozenset({"platform", "tenant"}))
        meter.set_platform_budget(BIG)
        router = _regional(meter, store, _transport(5, 5, calls))
        answers = [router.execute(_ctx(), _req(5, 5), call_id="call_m") for _ in range(20)]
        self.assertEqual(({a.output for a in answers}, len(calls), self.totals(store, ("tenant", "t_a", "t_a"))[0]),
                         ({"ok:t_a"}, 20, [200, 200]))
        self.assertEqual(router.unsettled_charges(store, "t_a"), ())  # nothing latched
        items = store.owed("t_a")  # kept whole, so any process sends them unchanged
        self.assertEqual(len(items), 20)
        self.assertEqual({(i.kind, i.event["type"], i.event["data"]["input_tokens"], i.event["data"]["cost_micro_usd"])
                          for i in items}, {("event", "meter.ai_usage", 5, 10)})
        self.assertEqual({i.event["event_id"] for i in items}, {a.metering.event_id for a in answers})
        self.assertEqual(store.owed("t_b"), ())  # not another tenant's to see
        self.assertEqual(router.execute(_ctx("t_b"), _req(5, 5)).output, "ok:t_b")  # nor to stop
        down[0] = False
        written.clear()
        self.assertEqual(router.deliver_owed(store, "t_a"), 20)
        self.assertEqual(sorted(e["event_id"] for e in written), sorted(i.event["event_id"] for i in items))
        self.assertEqual((router.deliver_owed(store), store.owed("t_a"), len(written)), (0, (), 20))  # once each

    def test_alerts_are_never_lost_and_never_turn_a_paid_reply_into_an_error(self) -> None:
        def sink_down(alert):
            raise ConnectionError("alert sink down")

        meter = _meter()
        meter.set_tenant_budget("t_a", BudgetPolicy(max_cost_micro_usd=1000))
        router = MeteredGatewayRouter(meter=meter, routes=ROUTES, transport=_transport(50, 50), alert_sink=sink_down)
        self.assertEqual(router.execute(_ctx(), _req(5, 5)).output, "ok:t_a")  # overrun 90, sink failing
        self.assertEqual([a.kind for a in router.undelivered_alerts()], ["overrun"])
        quiet = MeteredGatewayRouter(meter=_meter(), routes=ROUTES, transport=_transport(50, 50))  # no sink
        quiet.execute(_ctx(), _req(5, 5))
        self.assertEqual([a.kind for a in quiet.undelivered_alerts()], ["overrun"])

    def test_an_unusable_late_reply_still_sends_its_overrun_alert(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock)
        alerts: list = []
        events: list = []

        def late_and_malformed(route, req, ctx):
            clock.now += 61
            return ProviderResponse(output="x", input_tokens=1, output_tokens=1, cached_tokens=5)

        router = _regional(_regional_meter(events), store, late_and_malformed, alerts=alerts)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertFalse(err.exception.reservation_released)
        self.assertEqual([(a.kind, a.late) for a in alerts], [("overrun", True)])
        self.assertEqual(len(events), 1)

    def test_the_event_agent_id_comes_from_the_run_token_when_there_is_one(self) -> None:
        events: list = []
        router = MeteredGatewayRouter(meter=_meter(events), routes=ROUTES, transport=_transport(1, 1))
        router.execute(_ctx(run_id="run_1"), _req(1, 1))
        with self.assertRaises(ModelCallRefused) as err:  # slice 2: a body agent id beside a run token must match
            router.execute(_ctx(run_id="run_1"), _req(1, 1, agent_id="agent_spoofed"))
        self.assertEqual(err.exception.reason, "caller_mismatch")
        router.execute(_ctx(), _req(1, 1, agent_id="agent_body"))  # no run token: PLT-025 fallback, event only
        self.assertEqual([e["data"]["agent_id"] for e in events], [None, "agent_body"])


class EldonReviewRound1Tests(StoreHooks, unittest.TestCase):
    """Eldon's review of PR 732 at 3b630f65: repeat late commit, tenant-checked commit and release, random hold
    ids, pruning of finished holds, and a late reply whose pruned hold must not latch the store."""

    def test_a_late_hold_is_committed_once_only(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock)
        tenant = _layer("tenant", "t_a", cost=1000)
        hold = store.reserve("t_a", (tenant,), cost_micro_usd=40, tokens=0, attribution=Attribution(), ttl_s=30)
        clock.now += 30
        self.assertEqual(store.sweep(), (hold.hold_id,))
        self.assertTrue(store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=40, tokens=0).late)
        for _ in range(2):  # the reviewer's repro: three commits of 40 recorded 120
            with self.assertRaises(HoldNotFound):
                store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=40, tokens=0)
        self.assertEqual(self.totals(store, ("tenant", "t_a", "t_a"))[0], [40, 0])
        self.assertEqual([a.kind for a in store.alerts], ["overrun"])
        self.assertEqual(store.attribution("t_a").committed_by_agent, {})

    def test_commit_and_release_refuse_another_tenants_hold(self) -> None:
        store = self.store()
        tenant = _layer("tenant", "t_a", cost=1000)
        hold = store.reserve("t_a", (tenant,), cost_micro_usd=100, tokens=0, attribution=Attribution(), ttl_s=None)
        with self.assertRaises(HoldNotFound) as err:
            store.commit(hold.hold_id, tenant_id="t_b", cost_micro_usd=900, tokens=0)
        with self.assertRaises(HoldNotFound) as err_unknown:  # the same answer as for an unknown id: no probing
            store.commit("hold_nope", tenant_id="t_b", cost_micro_usd=1, tokens=0)
        self.assertEqual(str(err.exception), str(err_unknown.exception))
        self.assertFalse(store.release(hold.hold_id, tenant_id="t_b"))
        self.assertEqual(self.totals(store, ("tenant", "t_a", "t_a")), ([0, 0], [100, 0]))
        self.assertEqual(self.open_holds(store), 1)
        self.assertEqual(store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=100, tokens=0).alerts, ())
        self.assertEqual(self.totals(store, ("tenant", "t_a", "t_a")), ([100, 0], [0, 0]))

    def test_hold_ids_are_unguessable(self) -> None:
        store = self.store()
        ids = {store.reserve("t_a", (), cost_micro_usd=1, tokens=0, attribution=Attribution(), ttl_s=None).hold_id
               for _ in range(50)}
        ids.add(store.charge_unreserved("t_a", (), cost_micro_usd=1, tokens=0, attribution=Attribution()).hold_id)
        self.assertEqual(len(ids), 51)
        for hold_id in ids:
            self.assertRegex(hold_id, r"^(hold|op)_[A-Za-z0-9_-]{20,}$")  # a charge's hold id is its operation id
            self.assertNotRegex(hold_id, r"^(hold|op)_\d+$")

    def test_swept_holds_are_pruned_by_count_and_by_age(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock, released_retention_s=100, max_released_holds=3)
        layers = (_layer("tenant", "t_a", cost=10**6),)
        holds = [store.reserve("t_a", layers, cost_micro_usd=1, tokens=0, attribution=Attribution(), ttl_s=10)
                 for _ in range(5)]
        clock.now += 10
        self.assertEqual(len(store.sweep()), 5)
        self.assertEqual(set(store._holds), {h.hold_id for h in holds[2:]})  # the two oldest pruned by count
        with self.assertRaises(HoldNotFound):
            store.commit(holds[0].hold_id, tenant_id="t_a", cost_micro_usd=1, tokens=0)
        clock.now += 100
        store.sweep()
        self.assertEqual(store._holds, {})  # the rest pruned by age

    def test_heap_entries_of_holds_ended_before_their_ttl_are_pruned(self) -> None:
        store = self.store()
        layers = (_layer("tenant", "t_a", cost=10**9),)
        for _ in range(1000):
            h = store.reserve("t_a", layers, cost_micro_usd=1, tokens=0, attribution=Attribution(), ttl_s=3600)
            store.commit(h.hold_id, tenant_id="t_a", cost_micro_usd=1, tokens=0)
        store.sweep()
        self.assertLessEqual(len(store._expiries), 64)
        open_hold = store.reserve("t_a", layers, cost_micro_usd=1, tokens=0, attribution=Attribution(), ttl_s=3600)
        self.assertIn(open_hold.hold_id, [e[2] for e in store._expiries])

    def test_a_late_reply_after_its_hold_was_pruned_is_charged_without_latching_the_store(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock, released_retention_s=300)
        alerts: list = []
        events: list = []

        def very_late(route, req, ctx):
            clock.now += 61
            store.sweep()  # charged its estimate at its TTL (60), Q-923
            clock.now += 301
            store.sweep()  # pruned after its retention (300)
            return ProviderResponse(output="late", input_tokens=5, output_tokens=5)

        meter = _regional_meter(events)
        router = _regional(meter, store, very_late, alerts=alerts)
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertFalse(err.exception.reservation_released)
        # Only what exceeds the charged estimate (nothing here) is charged again: never the whole cost twice. The crash
        # charge's alert outlives the pruned hold record and is sent too (migration 0006).
        self.assertEqual([(a.kind, a.late, a.overrun_cost_micro_usd) for a in alerts],
                         [("overrun", True, 0), ("estimate_charged", True, 10)])
        # The reply's event (the real cost) names the original hold although its record is gone, and the crash
        # charge's event (the estimate, marked) outlives the record too (migration 0010).
        self.assertEqual([e["data"].get("estimate") for e in events], [None, True])
        self.assertEqual(events[0]["data"]["hold_id"], events[1]["data"]["hold_id"])
        self.assertEqual(self.totals(store, ("tenant", "t_a", "t_a"))[0], [10, 10])
        self.assertFalse(router.unsettled_charges(store, "t_a"))
        other = _regional(meter, store, _transport(1, 1))
        self.assertEqual(other.execute(_ctx("t_b"), _req(1, 1)).output, "ok:t_b")  # no latch for other tenants


class _SqlError(Exception):
    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


class _StandIn:
    """A stand-in connection: `answer` is what its server does with a statement."""

    def __init__(self, answer) -> None:
        self._answer, self.fetched, self.cancelled, self.terminated = answer, False, False, False

    async def fetch(self, sql, *args):
        self.fetched = True
        try:
            return await self._answer()
        except asyncio.CancelledError:
            self.cancelled = True
            raise

    def terminate(self) -> None:
        self.terminated = True


async def _healthy():
    return []


async def _silent():
    await asyncio.Event().wait()


def _blocked_by(attempt_s: float):
    """A live server whose statement is blocked: it ends it at its own limit (75% of ours) with 57014."""
    async def answer():
        await asyncio.sleep(max(1, int(attempt_s * 750)) / 1000)
        raise _SqlError("57014")
    return answer


def _raises(exc: BaseException):
    async def answer():
        raise exc
    return answer


@unittest.skipIf(sys.version_info < (3, 11), "the PostgreSQL store needs Python 3.11")
class IdleConnectionTests(unittest.TestCase):
    """Eldon's #915 D9, without a server: which failures drop the healthy idle connections of the store."""

    def db(self, attempt_s: float, answer, spares: int = 16):
        from gateway.budget_postgres import _Database

        db = _Database(dict, attempt_s, 8)
        self.addCleanup(db.close)
        watched = [_StandIn(_healthy), _StandIn(_healthy)]
        used = [_StandIn(answer) for _ in range(spares)]  # popped from the end, so the watched two are taken last

        async def connect():
            used.append(_StandIn(answer))
            return used[-1]
        db._idle[:] = watched + used
        db._connect = connect
        return db, watched, used

    def attempt(self, db, full: bool, cancel: bool = False) -> None:
        async def run():
            task = asyncio.ensure_future(db._once("SELECT 1", (), full))
            if cancel:
                await asyncio.sleep(0.01)
                task.cancel()
            await task
        with self.assertRaises(BaseException):
            asyncio.run(run())

    def test_a_blocked_call_keeps_the_healthy_idle_connections(self) -> None:
        def blocked_call(attempt_s: float, deadline_s: float):
            db, watched, used = self.db(attempt_s, _blocked_by(attempt_s))
            with self.assertRaises(BudgetStoreUnavailable):
                db.call("reserve", "SELECT 1", (), deadline_s)
            return db, watched, used
        pairs = ((2.0, 4.0), (0.3, 0.5), (2.0, 15.0))
        with ThreadPoolExecutor(len(pairs)) as pool:
            results = list(pool.map(lambda pair: blocked_call(*pair), pairs))
        for pair, (db, watched, used) in zip(pairs, results):
            with self.subTest(pair=pair):
                ran = [c for c in used if c.fetched]
                self.assertGreaterEqual(len(ran), 2)
                self.assertEqual([c.cancelled for c in ran], [True] + [False] * (len(ran) - 1))  # the last
                self.assertTrue(all(c.terminated and c not in db._idle for c in ran))  # never reused
                self.assertEqual([c.terminated for c in watched], [False, False])
                self.assertEqual(db._idle[:2], watched)

    def test_a_full_attempt_without_an_answer_drops_the_idle_connections(self) -> None:
        db, watched, used = self.db(0.3, _silent, spares=1)
        with self.assertRaises(BudgetStoreUnavailable):
            db.call("reserve", "SELECT 1", (), 0.5)
        self.assertTrue(used[0].cancelled and used[0].terminated)
        self.assertEqual([c.terminated for c in watched], [True, True])
        self.assertNotIn(watched[0], db._idle)

    def test_a_dead_server_drops_them_even_on_a_shortened_attempt(self) -> None:
        for exc in (OSError("broken pipe"), ConnectionResetError(), _SqlError("57P01"), _SqlError("08006")):
            with self.subTest(exc=exc):
                db, watched, used = self.db(2.0, _raises(exc), spares=1)
                self.attempt(db, full=False)
                self.assertTrue(used[0].terminated)
                self.assertEqual([c.terminated for c in watched], [True, True])
                self.assertEqual(db._idle, [])

    def test_a_cancelled_attempt_drops_them_only_when_it_was_full(self) -> None:
        for full in (False, True):
            with self.subTest(full=full):
                db, watched, used = self.db(2.0, _silent, spares=1)
                self.attempt(db, full=full, cancel=True)
                self.assertTrue(used[0].cancelled and used[0].terminated)
                self.assertEqual([c.terminated for c in watched], [full, full])
                self.assertEqual(db._idle, [] if full else watched)

    def test_a_statement_limit_keeps_them(self) -> None:
        db, watched, used = self.db(2.0, _raises(_SqlError("57014")), spares=1)
        self.attempt(db, full=True)
        self.assertTrue(used[0].terminated)
        self.assertEqual(db._idle, watched)


if __name__ == "__main__":
    unittest.main()
