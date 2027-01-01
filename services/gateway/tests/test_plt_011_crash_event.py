"""PLT-011 part 6 (migration 0010, contract 4 0.13.0): every usage event of a charge that had a hold names it
(`hold_id`), `estimate: true` stands where no usable usage came back, and a crash charge owes one usage event.

Every test that calls `self.store(...)` also runs on PostgreSQL (`test_plt_011_postgres.py`); the PostgreSQL-only parts
(the migration, the mixes of versions, the rights) are in `test_plt_011_postgres_crash_event.py`.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_plt_011_budget_store import (  # noqa: E402
    FakeClock,
    StoreHooks,
    _ctx,
    _layer,
    _meter,
    _regional,
    _regional_meter,
    _req,
    _transport,
    estimate_event,
)
from gateway import (  # noqa: E402
    Attribution,
    BudgetPolicy,
    BudgetRefusedError,
    BudgetStoreUnavailable,
    CallUsage,
    ModelCallRefused,
    ProviderResponse,
)

try:
    import evstream  # noqa: E402
except ImportError:  # pragma: no cover - jsonschema and services/blueprint/events on PYTHONPATH
    evstream = None

WHO = Attribution("ag", "gr")
LAYERS = (_layer("platform", "platform", cost=10**6), _layer("tenant", "t_a", cost=10**6))


def counted(events: list[dict]) -> list[dict]:
    """The consumer rule of contract 4 section 3 ("Which AI usage counts"): repeats dropped by `event_id`; of the
    events of one company with the same `hold_id` one counts, the one without `estimate` if there is one, otherwise
    the estimate with the lowest `event_id`; an event without `hold_id` counts by itself."""
    seen, by_hold, alone = set(), {}, []
    for e in events:
        if e["event_id"] in seen:
            continue
        seen.add(e["event_id"])
        key = e["data"].get("hold_id")
        if key is None:
            alone.append(e)
            continue
        key = (e["tenant_id"], key)
        best = by_hold.get(key)
        rank = (e["data"].get("estimate") is True, e["event_id"])
        if best is None or rank < (best["data"].get("estimate") is True, best["event_id"]):
            by_hold[key] = e
    return alone + list(by_hold.values())


class _Checks(unittest.TestCase):
    def valid(self, event: dict) -> None:
        if evstream is None:
            if os.environ.get("REQUIRE_EVSTREAM_TESTS") == "1":
                raise AssertionError("evstream is not importable")
            return
        result = evstream.validate_event(event, stamped=False)
        self.assertTrue(result.ok, result.as_dict())

    def estimate_of(self, event: dict, hold_id: str, inp: int, out: int) -> None:
        self.valid(event)
        self.assertEqual({k: event["data"].get(k) for k in ("input_tokens", "output_tokens", "cached_tokens",
                                                             "cost_micro_usd", "estimate", "hold_id")},
                         {"input_tokens": inp, "output_tokens": out, "cached_tokens": 0, "cost_micro_usd": inp + out,
                          "estimate": True, "hold_id": hold_id})


class HoldIdAndMarkTests(StoreHooks, _Checks):
    """Point 1 and 2: which events name the hold, and which carry the mark."""

    def test_a_reply_names_its_hold_and_carries_no_mark(self) -> None:
        store, events = self.store(), []
        _regional(_regional_meter(events), store, _transport(7, 3)).execute(_ctx(), _req(30, 20))
        (event,) = events
        self.valid(event)
        self.assertNotIn("estimate", event["data"])  # absent, never `false`
        self.assertTrue(event["data"]["hold_id"].startswith("hold_"))
        self.assertEqual((event["data"]["input_tokens"], event["data"]["output_tokens"]), (7, 3))

    def test_a_timeout_after_send_is_an_estimate_of_the_hold_naming_it(self) -> None:
        store, events = self.store(), []

        def times_out(route, req, ctx):
            raise TimeoutError("read timed out")
        with self.assertRaises(ModelCallRefused):
            _regional(_regional_meter(events), store, times_out).execute(_ctx(), _req(30, 20))
        (event,) = events
        self.estimate_of(event, event["data"]["hold_id"], 30, 20)
        self.assertEqual(self.totals(store, ("tenant", "t_a", "t_a"))[0], [50, 50])  # the hold's cost and tokens

    def test_a_reply_whose_usage_cannot_be_read_is_an_estimate_and_withheld(self) -> None:
        store, events = self.store(), []

        def broken(route, req, ctx):
            return ProviderResponse(output="secret words", input_tokens=-1, output_tokens=3)
        with self.assertRaises(ModelCallRefused) as err:
            _regional(_regional_meter(events), store, broken).execute(_ctx(), _req(30, 20))
        self.assertNotIn("secret", str(err.exception))
        (event,) = events
        self.estimate_of(event, event["data"]["hold_id"], 30, 20)

    def test_a_late_reply_withheld_after_the_sweep_is_real_and_names_the_same_hold(self) -> None:
        clock = FakeClock()
        store, events = self.store(clock=clock), []

        def slow(route, req, ctx):
            clock.now += 61
            store.sweep()  # charged at its TTL while the call was out
            return ProviderResponse(output="late", input_tokens=10, output_tokens=5)
        with self.assertRaises(ModelCallRefused):
            _regional(_regional_meter(events), store, slow).execute(_ctx(), _req(30, 20))
        real, estimate = events  # the reply's own event first, then the crash charge's event from the backlog
        self.valid(real)
        self.assertNotIn("estimate", real["data"])
        self.assertEqual((real["data"]["input_tokens"], real["data"]["output_tokens"]), (10, 5))
        self.estimate_of(estimate, real["data"]["hold_id"], 30, 20)
        self.assertEqual(counted(events), [real])
        self.assertEqual(counted([estimate, real]), [real])  # either order of arrival

    def test_a_reply_after_its_hold_was_pruned_names_the_original_hold(self) -> None:
        clock = FakeClock()
        store, events = self.store(clock=clock, released_retention_s=300), []
        marked: list = []
        mark = store.mark_sent

        def spy(hold_id, *, tenant_id, event=None):
            marked.append(hold_id)
            return mark(hold_id, tenant_id=tenant_id, event=event)
        store.mark_sent = spy

        def very_late(route, req, ctx):
            clock.now += 61
            store.sweep()
            clock.now += 301
            store.sweep()  # the hold's record is pruned
            return ProviderResponse(output="late", input_tokens=40, output_tokens=20)
        with self.assertRaises(ModelCallRefused):
            _regional(_regional_meter(events), store, very_late).execute(_ctx(), _req(30, 20))
        self.assertEqual({e["data"]["hold_id"] for e in events}, set(marked))  # the original hold, no new id
        (real,) = [e for e in events if "estimate" not in e["data"]]
        self.assertEqual(real["data"]["cost_micro_usd"], 60)  # the real cost, whole
        self.assertEqual(counted(events), [real])

    def test_an_owed_event_of_an_unsettled_charge_names_its_hold(self) -> None:
        store, events, marked = self.store(), [], []
        meter = _regional_meter(events)
        commit, mark = store.commit, store.mark_sent
        store.mark_sent = lambda hold_id, **kw: marked.append(hold_id) or mark(hold_id, **kw)

        def fails(*a, **kw):
            raise BudgetStoreUnavailable("down")
        store.commit = fails
        sink_down = [True]
        sink = meter._event_sink
        meter._event_sink = lambda e: (_ for _ in ()).throw(ConnectionError("down")) if sink_down[0] else sink(e)
        router = _regional(meter, store, _transport(7, 3))
        with self.assertRaises(BudgetRefusedError):
            router.execute(_ctx(), _req(30, 20))
        store.commit = commit
        sink_down[0] = False
        router.unsettled_charges(store, "t_a")  # the replay lands
        from test_plt_011_owed import end_claims
        end_claims(store)
        self.assertEqual(router.deliver_owed(store, "t_a", events_only=True), 1)
        (event,) = events  # sent later from the store, unchanged
        self.assertEqual(event["data"]["hold_id"], marked[0])
        self.assertNotIn("estimate", event["data"])

    def test_a_charge_without_a_hold_and_a_cache_hit_name_no_hold(self) -> None:
        events: list = []
        meter = _meter(events)
        meter.record_call(_ctx(), CallUsage(model_id="m", tier="mid", purpose="chat", input_tokens=0,
                                            output_tokens=0, cache_hit=True))
        meter.record_call(_ctx(), CallUsage(model_id="m", tier="mid", purpose="chat", input_tokens=5,
                                            output_tokens=5), enforce_budget=False, charge_store=False)
        self.assertEqual([("hold_id" in e["data"], "estimate" in e["data"]) for e in events],
                         [(False, False), (False, False)])
        with self.assertRaises(ValueError):  # a cache hit never has a hold, and a mark never lacks one
            CallUsage(model_id="m", tier="mid", purpose="chat", input_tokens=0, output_tokens=0, cache_hit=True,
                      hold_id="hold_1")
        with self.assertRaises(ValueError):
            CallUsage(model_id="m", tier="mid", purpose="chat", input_tokens=5, output_tokens=5, estimate=True)

    def test_the_meters_own_reservation_names_its_hold(self) -> None:
        events: list = []
        meter = _meter(events)
        meter.set_tenant_budget("t_a", BudgetPolicy(max_cost_micro_usd=10**6))
        holds: list = []
        reserve = meter.budget_store.reserve
        meter.budget_store.reserve = lambda *a, **kw: holds.append(reserve(*a, **kw)) or holds[-1]
        meter.record_call(_ctx(), CallUsage(model_id="m", tier="mid", purpose="chat", input_tokens=5,
                                            output_tokens=5))
        (event,) = events
        self.assertEqual(event["data"]["hold_id"], holds[0].hold_id)
        self.assertNotIn("estimate", event["data"])


class CrashChargeEventTests(StoreHooks, _Checks):
    """Points 3 and 4: the usage event of a crash charge, and a reply that still comes after it."""

    def crashed(self, clock, store, events):
        """A call whose gateway stopped after its mark (the exception ends the process's work), then its TTL passes."""
        def dies(route, req, ctx):
            raise KeyboardInterrupt  # propagates untouched: nothing is committed or released
        router = _regional(_regional_meter(events), store, dies)
        with self.assertRaises(KeyboardInterrupt):
            router.execute(_ctx(), _req(30, 20))
        clock.now += 61
        return router

    def test_a_crash_charge_owes_one_usage_event_of_the_hold_sent_once(self) -> None:
        clock = FakeClock()
        store, events = self.store(clock=clock), []
        router = self.crashed(clock, store, events)
        before = datetime.now(timezone.utc) - timedelta(seconds=2)
        (hold_id,) = store.sweep()
        after = datetime.now(timezone.utc) + timedelta(seconds=2)
        store.sweep()  # charged once, so owed once
        self.assertEqual(router.deliver_owed(store, "t_a", events_only=True), 1)
        self.assertEqual(router.deliver_owed(store, "t_a", events_only=True), 0)
        (event,) = events
        self.estimate_of(event, hold_id, 30, 20)
        self.assertEqual(event["tenant_id"], "t_a")
        self.assertEqual((event["actor"]["id"], event["correlation_id"]), ("agent_x", "corr_1"))
        at = datetime.strptime(event["occurred_at"], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
        self.assertTrue(before <= at <= after, (before, at, after))  # the time of the charge, not of the mark
        self.assertEqual(event["recorded_at"], event["occurred_at"])
        self.assertEqual(self.totals(store, ("tenant", "t_a", "t_a"))[0], [50, 50])

    def test_a_reply_after_the_crash_charge_is_owed_beside_its_estimate_and_counts_in_either_order(self) -> None:
        clock = FakeClock()
        store, events, alerts = self.store(clock=clock), [], []
        meter = _regional_meter(events)
        sink_down = [True]
        sink = meter._event_sink
        meter._event_sink = lambda e: (_ for _ in ()).throw(ConnectionError("down")) if sink_down[0] else sink(e)

        def slow(route, req, ctx):
            clock.now += 61
            store.sweep()  # the crash charge's event is owed and not sent yet
            return ProviderResponse(output="late", input_tokens=12, output_tokens=8)
        router = _regional(meter, store, slow, alerts=alerts)
        with self.assertRaises(ModelCallRefused):
            router.execute(_ctx(), _req(30, 20))
        owed = [i for i in store.owed("t_a") if i.kind == "event"]
        self.assertEqual(sorted(i.event["data"].get("estimate", False) for i in owed), [False, True])
        estimate_item = next(i for i in owed if i.event["data"].get("estimate"))
        kept = dict(estimate_item.event)
        sink_down[0] = False
        from test_plt_011_owed import end_claims
        end_claims(store)
        self.assertEqual(router.deliver_owed(store, "t_a", events_only=True), 2)
        self.assertEqual(router.deliver_owed(store, "t_a", events_only=True), 0)  # neither is sent twice
        real = next(e for e in events if "estimate" not in e["data"])
        estimate = next(e for e in events if e["data"].get("estimate"))
        self.assertEqual(estimate, kept)  # the marked event is not changed
        self.assertEqual(real["data"]["hold_id"], estimate["data"]["hold_id"])
        self.valid(real)
        self.assertEqual((counted([estimate, real]), counted([real, estimate])), ([real], [real]))

    def test_a_mark_with_an_event_that_is_not_the_holds_own_estimate_is_refused(self) -> None:
        store = self.store()
        hold = store.reserve("t_a", LAYERS, cost_micro_usd=40, tokens=4, attribution=WHO, ttl_s=600)
        other = store.reserve("t_a", LAYERS, cost_micro_usd=40, tokens=4, attribution=WHO, ttl_s=600)
        good = estimate_event(hold)
        bad = {"other tenant": {**good, "tenant_id": "t_b"},
               "other hold": {**good, "data": {**good["data"], "hold_id": other.hold_id}},
               "no mark": {**good, "data": {k: v for k, v in good["data"].items() if k != "estimate"}},
               "false mark": {**good, "data": {**good["data"], "estimate": False}},
               "other cost": {**good, "data": {**good["data"], "cost_micro_usd": 39}},
               "other tokens": {**good, "data": {**good["data"], "output_tokens": 3}},
               "cached": {**good, "data": {**good["data"], "cached_tokens": 1}},
               "other type": {**good, "type": "meter.storage"},
               "no id": {**good, "event_id": ""}}
        for name, event in bad.items():
            with self.subTest(name), self.assertRaises((ValueError, BudgetStoreUnavailable)):
                store.mark_sent(hold.hold_id, tenant_id="t_a", event=event)
        self.assertTrue(store.release(hold.hold_id, tenant_id="t_a"))  # never marked: it ends free
        store.mark_sent(other.hold_id, tenant_id="t_a", event=estimate_event(other))

    def test_an_event_that_cannot_be_built_at_the_mark_sends_nothing_and_frees_the_hold(self) -> None:
        store, events, calls = self.store(), [], []
        meter = _regional_meter(events)
        build = meter.usage_event

        def usage_event(ctx, usage, **kw):
            if usage.estimate:
                raise ValueError("not buildable")
            return build(ctx, usage, **kw)
        meter.usage_event = usage_event
        with self.assertRaises(BudgetRefusedError) as err:
            _regional(meter, store, _transport(7, 3, calls)).execute(_ctx(), _req(30, 20))
        self.assertEqual((err.exception.reason, err.exception.reservation_released), ("meter_unavailable", True))
        self.assertEqual((calls, events, self.open_holds(store)), ([], [], 0))


class InProcessCrashEventTests(_Checks):
    """The in-process store's own clock for the time of the charge, and a repeat mark (not run on PostgreSQL, whose
    clock is the database's; its repeat is in `test_plt_011_postgres_crash_event.py`)."""

    def test_the_event_carries_the_time_of_the_charge_and_a_repeat_mark_keeps_the_first(self) -> None:
        from gateway import LocalBudgetStore

        clock, wall = FakeClock(), [datetime(2027, 1, 1, 9, 0, tzinfo=timezone.utc)]
        store = LocalBudgetStore(clock=clock, wall_clock=lambda: wall[0])
        hold = store.reserve("t_a", LAYERS, cost_micro_usd=40, tokens=4, attribution=WHO, ttl_s=60)
        first, second = estimate_event(hold), estimate_event(hold)
        store.mark_sent(hold.hold_id, tenant_id="t_a", event=first)
        store.mark_sent(hold.hold_id, tenant_id="t_a", event=second)  # a repeat is harmless and keeps the first
        clock.now += 61
        wall[0] += timedelta(minutes=5, milliseconds=7)
        self.assertEqual(store.sweep(), (hold.hold_id,))
        (item,) = [i for i in store.owed("t_a") if i.kind == "event"]
        self.assertEqual((item.owed_id, item.event["occurred_at"], item.event["recorded_at"]),
                         (first["event_id"], "2027-01-01T09:05:00.007Z", "2027-01-01T09:05:00.007Z"))
        self.assertEqual({k: v for k, v in item.event.items() if not k.endswith("_at")},
                         {k: v for k, v in first.items() if not k.endswith("_at")})


if __name__ == "__main__":
    unittest.main()
