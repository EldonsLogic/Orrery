"""PLT-011 slice C1: usage events and alerts that are owed (migration 0004) are kept by the store in the same step as
the charge that owes them, claimed for a while by whoever sends them, and cleared only by that claim. Every test that
calls `self.store(` also runs on PostgreSQL (`test_plt_011_postgres.py`); killed processes and two processes at once
are in `test_plt_011_postgres_owed.py`.
"""
from __future__ import annotations

from pathlib import Path
import sys
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_plt_011_budget_store import (  # noqa: E402
    mark,
    FakeClock, StoreHooks, _ctx, _layer, _regional, _regional_meter, _req, _transport)
from test_plt_011_shared_latch import WHO, owed  # noqa: E402
from gateway import BudgetRefusedError, BudgetStoreUnavailable, LocalBudgetStore  # noqa: E402
from gateway.budget_store import OverrunAlert, TenantLatched, new_op_id  # noqa: E402

CAPPED = (_layer("platform", "platform", cost=100), _layer("tenant", "t_a", cost=1000))


def layers(tenant: str = "t_a") -> tuple:
    return (_layer("platform", "platform", cost=10**6), _layer("tenant", tenant, cost=1000))


def end_claims(store) -> None:
    """Every claim's lease ends now (the in-process store's entries, or the database rows)."""
    if isinstance(store, LocalBudgetStore):
        for entry in store._owed.values():
            entry[2] = None if entry[2] is None else entry[2] - 3601
    else:
        sys.modules["test_plt_011_postgres"].DB.admin(
            "UPDATE gateway_budget.owed SET leased_until = leased_until - interval '3601 seconds'")


def event(tenant: str = "t_a", event_id: str = "e_1") -> dict:
    return {"event_id": event_id, "tenant_id": tenant, "type": "meter.ai_usage"}


class OwedStoreTests(StoreHooks, unittest.TestCase):
    def sent(self, store, tenant: str = "t_a", lay: tuple | None = None):
        hold = store.reserve(tenant, lay or layers(tenant), cost_micro_usd=40, tokens=4, attribution=WHO, ttl_s=600)
        mark(store, hold, tenant)
        return hold

    def commit(self, store, hold, cost: int = 50, claim: str | None = "c_1", **kw):
        return store.commit(hold.hold_id, tenant_id=hold.tenant_id, cost_micro_usd=cost, tokens=4,
                            event=event(hold.tenant_id), owed_by=claim, **kw)

    def test_a_commit_owes_its_event_and_alerts_held_by_its_claim_until_it_acknowledges_them(self) -> None:
        store = self.store()
        hold = self.sent(store)
        outcome = self.commit(store, hold)
        keys = ((hold.hold_id, "event"), (hold.hold_id, "overrun"))
        self.assertEqual(sorted(i.key for i in store.owed("t_a")), sorted(keys))
        self.assertEqual([a.kind for a in outcome.alerts], ["overrun"])
        self.assertFalse(outcome.owed_backlog)  # its own items are held by its claim
        self.assertEqual(store.claim_owed("t_a", claim="c_2"), ())  # nobody else takes them meanwhile
        self.assertEqual(store.ack_owed("t_a", "c_2", keys), 0)  # nor clears them
        self.assertEqual(store.ack_owed("t_b", "c_1", keys), 0)  # nor does another tenant
        self.assertEqual(store.ack_owed("t_a", "c_1", keys), 2)
        self.assertEqual(store.owed("t_a"), ())

    def test_a_repeat_of_a_commit_that_landed_owes_nothing_again(self) -> None:
        store = self.store()
        hold = self.sent(store)
        self.commit(store, hold, op_id="op_1")
        store.ack_owed("t_a", "c_1", tuple(i.key for i in store.owed("t_a")))
        again = self.commit(store, hold, op_id="op_1")  # a lost answer, asked again with the same operation id
        self.assertEqual((store.owed("t_a"), again.overrun_cost_micro_usd), ((), 10))

    def test_a_claim_that_ended_is_taken_over_and_its_old_holder_clears_nothing(self) -> None:
        store = self.store()
        hold = self.sent(store)
        self.commit(store, hold)  # the committing process dies before it sends anything
        self.sent(store)  # its own event, still held by its claim, stops nobody
        end_claims(store)
        self.sent(store)  # nor once its claim ended: an owed event never stops its tenant (fix round 1 of #988)
        self.assertTrue(store.charge_unreserved("t_a", layers(), cost_micro_usd=1, tokens=1, attribution=WHO,
                                                owed_by="c_3").owed_backlog)  # the next commit of the tenant sees it
        items = store.claim_owed("t_a", claim="c_2")
        self.assertEqual(sorted((i.kind, i.tries) for i in items), [("event", 1), ("overrun", 1)])
        self.assertEqual(items[0].tenant_id, "t_a")
        self.assertEqual(store.claim_owed("t_a", claim="c_4"), ())  # claimed: never handed out twice
        self.assertEqual(store.ack_owed("t_a", "c_1", tuple(i.key for i in items)), 0)  # the old claim is fenced
        self.assertEqual(store.ack_owed("t_a", "c_2", tuple(i.key for i in items)), 2)

    def test_a_tenant_sees_and_claims_only_its_own_and_the_store_wide_claim_gets_every_tenant(self) -> None:
        store = self.store()
        for tenant in ("t_a", "t_b"):
            self.commit(store, self.sent(store, tenant))
        end_claims(store)
        self.assertEqual({i.tenant_id for i in store.owed("t_b")}, {"t_b"})
        claimed = store.claim_owed("t_b", claim="c_b")
        self.assertEqual({(i.tenant_id, i.event and i.event["tenant_id"]) for i in claimed},
                         {("t_b", "t_b"), ("t_b", None)})
        self.assertEqual({i.tenant_id for i in store.claim_owed(None, claim="c_all")}, {"t_a"})

    def test_an_event_of_another_tenant_is_refused_and_nothing_is_charged(self) -> None:
        store = self.store()
        hold = self.sent(store)
        with self.assertRaises((ValueError, BudgetStoreUnavailable)):
            store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=50, tokens=4, event=event("t_b"), owed_by="c")
        with self.assertRaises((ValueError, BudgetStoreUnavailable)):
            store.charge_unreserved("t_a", layers(), cost_micro_usd=5, tokens=1, attribution=WHO, event=event("t_b"))
        self.assertEqual((self.totals(store, ("tenant", "t_a", "t_a"))[0], store.owed("t_a")), ([0, 0], ()))

    def test_a_replay_owes_its_alerts_on_the_same_layers_and_thresholds_to_any_process(self) -> None:
        store = self.store()
        hold = self.sent(store, lay=CAPPED)
        store.record_unsettled(owed(hold, cost=120, tokens=4))  # the commit failed; its replay lands above the cap
        self.assertEqual(store.settle_unsettled("t_a"), ())
        (a, b) = sorted(store.claim_owed("t_a", claim="c_r"), key=lambda i: i.kind)
        self.assertEqual([(i.kind, i.alert.overrun_cost_micro_usd, i.alert.late, i.alert.hold_id) for i in (a, b)],
                         [("overrun", 80, False, hold.hold_id), ("platform_over_cap", 80, False, hold.hold_id)])
        self.assertEqual(store.settle_unsettled("t_a"), ())  # settling again owes nothing again
        self.assertEqual(store.claim_owed("t_a", claim="c_s"), ())

    def test_an_event_recorded_with_an_unsettled_charge_is_owed_and_sent_without_stopping_the_tenant(self) -> None:
        store = self.store()
        c = owed(charge_due=False, event_due=True, event=event())
        store.record_unsettled(c)
        self.sent(store)  # owed, not latched (Eldon's answer A on #988)
        self.assertEqual(store.settle_unsettled("t_a"), ())
        self.sent(store, "t_b")
        store.record_unsettled(c)  # a repeat of the record
        (item,) = store.claim_owed("t_a", claim="c_1")
        self.assertEqual((item.owed_id, item.event["event_id"], item.tries), (c.charge_id, "e_1", 2))
        store.ack_owed("t_a", "c_1", (item.key,))
        store.record_unsettled(c)  # a late repeat after delivery never owes it again
        self.assertEqual(store.owed("t_a"), ())
        stray = owed(charge_due=False, event_due=True, event=event("t_b"))  # not this tenant's: a person decides
        store.record_unsettled(stray)
        with self.assertRaises(TenantLatched):
            self.sent(store)
        self.assertEqual(store.owed("t_a"), ())


    def test_a_commit_that_lands_after_its_event_was_given_up_leaves_the_event_free(self) -> None:
        # The answer timed out, the meter write failed (the event is given up), then the commit landed after all.
        store = self.store()
        hold = self.sent(store)
        store.record_unsettled(owed(hold, charge_due=False, event_due=True, event=event()))
        self.commit(store, hold)  # claims its alert, never the given-up event
        self.assertEqual([i.kind for i in store.claim_owed("t_a", claim="c_2")], ["event"])

    def test_a_late_commit_within_its_estimate_replayed_by_a_settle_owes_its_late_alert(self) -> None:
        # Finding 5a of #988: a late reply always alerts (contract 6.3), also with nothing over the estimate.
        clock = FakeClock()
        store = self.store(clock=clock)
        hold = store.reserve("t_a", layers(), cost_micro_usd=40, tokens=4, attribution=WHO, ttl_s=30)
        mark(store, hold, "t_a")
        clock.now += 31
        store.record_unsettled(owed(hold, cost=30, tokens=4))
        self.assertEqual(store.settle_unsettled("t_a"), ())
        (a,) = store.claim_owed("t_a", claim="c_l")
        self.assertEqual((a.kind, a.alert.late, a.alert.overrun_cost_micro_usd), ("overrun", True, 0))

    def test_a_charge_without_a_hold_owes_its_event_under_its_own_id_and_tenant(self) -> None:
        # Eldon's Low 8 on #988: `charge_owing` owes the event of a charge without a hold (no claim: free at once).
        store = self.store()
        out = store.charge_unreserved("t_a", layers(), cost_micro_usd=5, tokens=1, attribution=WHO, event=event())
        (item,) = [i for i in store.claim_owed("t_a", claim="c_1") if i.kind == "event"]
        self.assertEqual((item.owed_id, item.event["event_id"], item.tenant_id), (out.hold_id, "e_1", "t_a"))
        self.assertEqual(store.claim_owed("t_b", claim="c_2"), ())

    def test_items_that_keep_failing_never_hold_back_another_tenant(self) -> None:
        # Finding 4 of #988: never tried first, then the longest since its last try.
        store = self.store()
        for i in range(100):
            store.record_unsettled(owed(charge_due=False, event_due=True, event=event(event_id=f"e_{i}")))
        store.record_unsettled(owed(tenant="t_b", charge_due=False, event_due=True, event=event("t_b", "e_b"),
                                    layers=layers("t_b")))
        self.assertEqual({i.tenant_id for i in store.claim_owed(None, claim="r_1", limit=100)}, {"t_a"})
        end_claims(store)  # every send of t_a failed; the claims ended
        self.assertIn("t_b", {i.tenant_id for i in store.claim_owed(None, claim="r_2", limit=100)})


class OwedRouterTests(StoreHooks, unittest.TestCase):
    def router(self, store, events: list, alerts: list, **kw):
        meter = _regional_meter(events)
        return meter, _regional(meter, store, kw.pop("transport", _transport(8, 5)), alerts=alerts, **kw)

    def test_a_call_delivers_its_event_and_alert_once_and_leaves_nothing_owed(self) -> None:
        store, events, alerts = self.store(), [], []
        _, router = self.router(store, events, alerts)
        router.execute(_ctx(), _req(5, 5))  # 13 against an estimate of 10: an overrun
        self.assertEqual(([a.kind for a in alerts], len(events), store.owed("t_a")), (["overrun"], 1, ()))
        self.assertEqual(router.deliver_owed(store, "t_a"), 0)

    def test_a_commit_whose_answer_was_lost_writes_its_event_once_and_leaves_it_not_owed(self) -> None:
        store, events, alerts = self.store(), [], []
        real = store.commit

        def lost(*a, **kw):  # the commit lands, then its answer is lost
            real(*a, **kw)
            raise ConnectionError("answer lost")
        store.commit = lost
        _, router = self.router(store, events, alerts, transport=_transport(5, 5))
        with self.assertRaises(BudgetRefusedError):
            router.execute(_ctx(), _req(5, 5))
        self.assertEqual((len(events), [i.kind for i in store.owed("t_a")]), (1, []))
        end_claims(store)
        self.assertEqual((router.deliver_owed(store), len(events)), (0, 1))  # never sent a second time

    def test_a_failed_alert_sink_leaves_the_alert_owed_and_a_later_delivery_sends_it_once(self) -> None:
        store, events, alerts, down = self.store(), [], [], [True]

        def sink(alert):
            if down[0]:
                raise ConnectionError("alert sink down")
            alerts.append(alert)
        meter = _regional_meter(events)
        router = _regional(meter, store, _transport(8, 5), alerts=[])
        router._alert_sink = sink
        router.execute(_ctx(), _req(5, 5))
        self.assertEqual([i.kind for i in store.owed("t_a")], ["overrun"])  # the event was sent and acknowledged
        self.assertEqual(router.deliver_owed(store, "t_a"), 0)  # still held by the call's own claim
        end_claims(store)
        self.assertEqual(router.deliver_owed(store), 0)  # the sink is still down: nothing acknowledged
        self.assertEqual([i.kind for i in store.owed("t_a")], ["overrun"])
        self.assertEqual(len(router.undelivered_alerts()), 1)  # kept once, however often it fails
        end_claims(store)
        down[0] = False
        self.assertEqual(router.deliver_owed(store), 1)
        self.assertEqual(([a.kind for a in alerts], router.deliver_owed(store)), (["overrun"], 0))
        self.assertEqual(router.undelivered_alerts(), ())  # dropped once a sink took it

    def test_a_failed_event_sink_leaves_the_event_owed_and_it_is_sent_unchanged_once(self) -> None:
        store, events, alerts, down = self.store(), [], [], [True]
        meter = _regional_meter(events)
        real = meter._event_sink

        def sink(e):
            if down[0]:
                raise ConnectionError("event sink down")
            real(e)
        meter._event_sink = sink
        router = _regional(meter, store, _transport(5, 5), alerts=alerts)
        self.assertEqual(router.execute(_ctx(), _req(5, 5)).output, "ok:t_a")  # stored with its cost: answered
        (item,) = store.owed("t_a")
        down[0] = False
        router.execute(_ctx(), _req(5, 5))  # the next call sends its own event, then what is owed
        self.assertEqual([e["event_id"] for e in events][1:], [item.event["event_id"]])
        self.assertEqual((len(events), store.owed("t_a")), (2, ()))

    def test_a_failed_commit_whose_event_was_not_written_owes_it_once_and_latches_until_settled(self) -> None:
        store, events, alerts = self.store(), [], []
        real_commit, meter = store.commit, _regional_meter(events)
        store.commit = lambda *a, **kw: (_ for _ in ()).throw(BudgetStoreUnavailable("out"))
        meter._event_sink = lambda e: (_ for _ in ()).throw(ConnectionError("event sink down"))
        router = _regional(meter, store, _transport(8, 5), alerts=alerts)
        with self.assertRaises(BudgetRefusedError):
            router.execute(_ctx(), _req(5, 5))
        store.commit = real_commit
        meter._event_sink = events.append
        (charge,) = store.settle_unsettled("t_a") or (None,)
        self.assertIsNone(charge)  # the replay landed
        self.assertEqual(router.deliver_owed(store, "t_a"), 2)  # the event, and the replay's overrun alert
        self.assertEqual(([a.kind for a in alerts], len(events), router.deliver_owed(store)), (["overrun"], 1, 0))



class OwedRoundOneTests(StoreHooks, unittest.TestCase):
    """Fix round 1 of #988, with Eldon's answer A: a usage event stored with its cost but not sent stays owed and the
    call is answered; an event that could not be built still latches; delivery on a call is short."""

    def setup(self, store, *, transport=None, event_down=None, alert_down=None):
        events, alerts, calls = [], [], []
        meter = _regional_meter(events)
        real = meter._event_sink

        def event_sink(e):
            if event_down and event_down[0]:
                raise ConnectionError("event sink down")
            real(e)

        def alert_sink(a):
            alerts.append(a)
            if alert_down and alert_down[0]:
                raise ConnectionError("alert sink down")
        meter._event_sink = event_sink
        inner = transport or _transport(5, 5)

        def counted(route, req, ctx):
            calls.append(ctx.tenant_id)
            return inner(route, req, ctx)
        router = _regional(meter, store, counted, alerts=[])
        router._alert_sink = alert_sink
        return store, router, events, alerts, calls

    def events_owed(self, store) -> int:
        return sum(i.kind == "event" for i in store.owed("t_a"))

    def test_two_calls_at_once_while_the_event_sink_is_down_are_answered_and_their_events_owed(self) -> None:
        gate = threading.Barrier(2, timeout=10)
        inner = _transport(5, 5)

        def both_sent(route, req, ctx):
            if gate is not None:
                gate.wait()  # both calls dispatched before either commits
            return inner(route, req, ctx)
        store, router, events, _, calls = self.setup(self.store(), transport=both_sent, event_down=[True])

        def two_at_once() -> list:
            errors: list = []

            def run():
                try:
                    router.execute(_ctx(), _req(5, 5))
                except BudgetRefusedError as exc:
                    errors.append(exc.reason)
            threads = [threading.Thread(target=run) for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(30)
            return errors
        self.assertEqual((two_at_once(), len(calls), self.events_owed(store)), ([], 2, 2))
        gate = None
        self.assertEqual((two_at_once(), len(calls), self.events_owed(store), events), ([], 4, 4, []))

    def test_a_commit_whose_answer_was_lost_while_the_event_sink_is_down_owes_its_event_and_settles(self) -> None:
        store, router, _, _, calls = self.setup(self.store(), event_down=[True])
        real, once = store.commit, [True]

        def lost(*a, **kw):
            out = real(*a, **kw)
            if once:
                once.clear()
                raise ConnectionError("answer lost")
            return out
        store.commit = lost
        with self.assertRaises(BudgetRefusedError):  # the commit's answer is unknown: refused, as before
            router.execute(_ctx(), _req(5, 5))
        self.assertEqual(router.execute(_ctx(), _req(5, 5)).output, "ok:t_a")  # replayed once, then answered
        self.assertEqual((len(calls), self.events_owed(store), self.totals(store, ("tenant", "t_a", "t_a"))[0]),
                         (2, 2, [20, 20]))

    def test_a_call_delivers_its_tenants_event_past_alerts_that_keep_failing(self) -> None:
        # A call sends owed usage events before anything else, so alerts that keep failing never hold them back.
        event_down, alert_down = [False], [True]
        store, router, events, _, calls = self.setup(self.store(), transport=_transport(8, 5), event_down=event_down,
                                                     alert_down=alert_down)
        for _ in range(4):
            router.execute(_ctx(), _req(5, 5))  # each overruns; each alert fails
        end_claims(store)
        event_down[0] = True
        router.execute(_ctx(), _req(5, 5))  # answered; its event is owed
        event_down[0] = False
        self.assertEqual(router.execute(_ctx(), _req(5, 5)).output, "ok:t_a")
        self.assertEqual((self.events_owed(store), len(calls)), (0, 6))

    def test_a_call_delivers_every_event_left_by_calls_that_ran_while_the_sink_was_down(self) -> None:
        event_down = [True]
        store, router, events, _, calls = self.setup(self.store(), event_down=event_down)
        for _ in range(5):
            store.record_unsettled(owed(charge_due=False, event_due=True, event=event(event_id=new_op_id())))
        event_down[0] = False
        self.assertEqual(router.execute(_ctx(), _req(5, 5)).output, "ok:t_a")
        # its own event, then 3 owed events, then 2 more in the pass that takes any kind
        self.assertEqual((len(events), self.events_owed(store), len(calls)), (6, 0, 1))

    def test_a_delivery_takes_no_new_item_after_its_time_limit(self) -> None:
        store, router, events, *_ = self.setup(self.store())
        for _ in range(3):
            store.record_unsettled(owed(charge_due=False, event_due=True, event=event(event_id=new_op_id())))
        real = router._meter._event_sink

        def slow(e):
            time.sleep(0.2)
            real(e)
        router._meter._event_sink = slow
        self.assertEqual((router.deliver_owed(store, "t_a", deadline_s=0.1), self.events_owed(store)), (1, 2))

    def test_a_call_tries_at_most_one_failing_alert_of_the_backlog(self) -> None:
        store, router, _, alerts, _ = self.setup(self.store(), transport=_transport(8, 5), alert_down=[True])
        for _ in range(5):
            router.execute(_ctx(), _req(5, 5))
        end_claims(store)
        alerts.clear()
        router.execute(_ctx(), _req(5, 5))
        self.assertEqual(len(alerts), 2)  # its own alert, then the backlog stops at its first failure

    def test_a_router_without_an_alert_sink_never_clears_an_owed_alert(self) -> None:
        store, router, _, alerts, _ = self.setup(self.store(), transport=_transport(8, 5))
        sink, router._alert_sink = router._alert_sink, None
        router.execute(_ctx(), _req(5, 5))  # its own alert: no sink took it, so it stays owed
        self.assertEqual(([i.kind for i in store.owed("t_a")], len(router.undelivered_alerts())), (["overrun"], 1))
        end_claims(store)
        self.assertEqual((router.deliver_owed(store), [i.kind for i in store.owed("t_a")]), (0, ["overrun"]))
        router._alert_sink = sink  # nor leased it away from a router that has one
        self.assertEqual((router.deliver_owed(store), [a.kind for a in alerts]), (1, ["overrun"]))

    def test_a_delivery_never_clears_an_event_it_failed_to_send_and_frees_it_at_once(self) -> None:
        event_down = [True]
        store, router, events, *_ = self.setup(self.store(), event_down=event_down)
        router.execute(_ctx(), _req(5, 5))
        self.assertEqual(len(store.claim_owed("t_a", claim="c_free")), 1)  # the call freed its event at once
        end_claims(store)
        self.assertEqual((router.deliver_owed(store), self.events_owed(store)), (0, 1))
        self.assertEqual(len(store.claim_owed("t_a", claim="c_next")), 1)  # freed: no wait for the lease
        end_claims(store)
        event_down[0] = False
        self.assertEqual((router.deliver_owed(store), len(events), self.events_owed(store)), (1, 1, 0))

    def test_each_item_is_acknowledged_as_soon_as_it_is_sent(self) -> None:
        store, router, events, *_ = self.setup(self.store())
        for i in range(2):
            store.record_unsettled(owed(charge_due=False, event_due=True, event=event(event_id=f"e_{i}")))
        taken: list = []
        real = router._meter._event_sink

        def slow(e):  # the second send outlasts the lease and another process claims what it can
            if len(events) == 1:
                end_claims(store)
                taken.extend(store.claim_owed(None, claim="other"))
            real(e)
        router._meter._event_sink = slow
        self.assertEqual(router.deliver_owed(store), 1)
        self.assertEqual([i.event["event_id"] for i in taken], ["e_1"])  # the first was already acknowledged

    def test_a_dead_event_path_costs_each_call_one_send_and_no_backlog(self) -> None:
        # Eldon's Medium 2: answered calls must not retry a dead path. Measured: sends per call, and time per call.
        tries, event_down = [], [True]
        store, router, events, *_ = self.setup(self.store(), event_down=event_down)
        sink = router._meter._event_sink

        def counted(e):
            tries.append(e["event_id"])
            sink(e)
        router._meter._event_sink = counted
        for _ in range(5):
            store.record_unsettled(owed(charge_due=False, event_due=True, event=event(event_id=new_op_id())))
        end_claims(store)
        started = time.monotonic()
        for _ in range(10):
            self.assertEqual(router.execute(_ctx(), _req(5, 5)).output, "ok:t_a")
        per_call = (time.monotonic() - started) / 10
        self.assertEqual((len(tries), self.events_owed(store), events), (10, 15, []))  # one send each: its own
        self.assertLess(per_call, 0.25)
        event_down[0] = False
        self.assertEqual(router.execute(_ctx(), _req(5, 5)).output, "ok:t_a")
        self.assertEqual(len(tries), 17)  # its own, 3 owed events, 3 more of any kind: 7 sends, the rest wait

    def test_a_slow_event_sink_of_one_tenant_never_holds_up_another(self) -> None:
        # The router sends the event outside the meter's lock, so t_b's call does not wait for t_a's send.
        store, router, events, *_ = self.setup(self.store())
        sink, started = router._meter._event_sink, threading.Event()

        def slow(e):
            if e["tenant_id"] == "t_a":
                started.set()
                time.sleep(1.0)
                raise ConnectionError("event sink timed out")
            sink(e)
        router._meter._event_sink = slow
        a = threading.Thread(target=router.execute, args=(_ctx(), _req(5, 5)))
        a.start()
        self.assertTrue(started.wait(5))
        t0 = time.monotonic()
        self.assertEqual(router.execute(_ctx("t_b"), _req(5, 5)).output, "ok:t_b")
        self.assertLess(time.monotonic() - t0, 0.5)
        a.join(10)
        self.assertEqual((self.events_owed(store), [e["tenant_id"] for e in events]), (1, ["t_b"]))

    def test_an_event_that_could_not_be_built_is_refused_and_latches_as_before(self) -> None:
        event_down = [True]
        store, router, events, _, calls = self.setup(self.store(), event_down=event_down)
        build = router._meter.usage_event

        def usage_event(ctx, usage, **kw):
            if ctx.tenant_id == "t_a" and not usage.estimate:  # the event kept at the mark is built
                raise ValueError("not buildable")
            return build(ctx, usage, **kw)
        router._meter.usage_event = usage_event
        for _ in range(2):
            with self.assertRaises(BudgetRefusedError):
                router.execute(_ctx(), _req(5, 5))
        self.assertEqual((len(calls), self.events_owed(store)), (1, 0))  # the second never reached the provider
        (charge,) = router.unsettled_charges(store, "t_a")
        self.assertEqual((charge.stage, charge.event), ("meter", None))
        event_down[0] = False
        self.assertEqual(router.execute(_ctx("t_b"), _req(5, 5)).output, "ok:t_b")  # another tenant goes on

    def test_a_meter_record_failing_after_the_commit_is_refused_counted_and_owed_without_a_latch(self) -> None:
        # Fix round 2 of #988 (Medium): the cost and the event are already stored in one commit, so the call is
        # refused, its cost counts, its event stays owed, and the tenant's next call still runs (no latch).
        store, router, events, _, calls = self.setup(self.store())
        real = router._meter.record_call
        router._meter.record_call = lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("meter record failed"))
        tenant = ("tenant", "t_a", "t_a")
        with self.assertRaises(BudgetRefusedError) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertEqual(err.exception.reason, "meter_unavailable")
        one = list(self.totals(store, tenant)[0])  # a copy: the in-process store hands its own list
        self.assertGreater(one[0], 0)  # the cost is counted
        self.assertEqual((self.events_owed(store), router.unsettled_charges(store, "t_a"), events), (1, (), []))
        with self.assertRaises(BudgetRefusedError):
            router.execute(_ctx(), _req(5, 5))  # not latched: it reaches the provider and is charged again
        self.assertEqual((len(calls), self.events_owed(store)), (2, 2))
        self.assertEqual(self.totals(store, tenant)[0], [2 * v for v in one])
        owed_ids = sorted(i.event["event_id"] for i in store.owed("t_a") if i.kind == "event")
        router._meter.record_call = real
        self.assertEqual(router.execute(_ctx(), _req(5, 5)).output, "ok:t_a")
        self.assertEqual(sorted(e["event_id"] for e in events[1:]), owed_ids)  # each owed event once, its own id
        self.assertEqual((len(events), self.events_owed(store)), (3, 0))

    def test_a_late_reply_owes_the_event_of_its_excess_charge_and_stays_refused(self) -> None:
        # Eldon's Low 8: the event of a late excess charge (the hold ended and was pruned) is owed with it.
        from gateway import HoldNotFound
        store, router, events, _, calls = self.setup(self.store(), transport=_transport(8, 5), event_down=[True])
        store.commit = lambda *a, **kw: (_ for _ in ()).throw(HoldNotFound("pruned"))
        with self.assertRaises(Exception) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertEqual(getattr(err.exception, "reason", None), "chain_exhausted")
        (item,) = [i for i in store.owed("t_a") if i.kind == "event"]
        self.assertEqual((item.event["data"]["output_tokens"], item.event["tenant_id"]), (5, "t_a"))

    def test_an_event_the_sink_always_rejects_never_holds_back_an_owed_alert(self) -> None:
        # Advisor pass 2: the pass that takes any kind always runs, so one rejected event never blocks alerts.
        alert_down = [True]
        store, router, events, alerts, _ = self.setup(self.store(), transport=_transport(8, 5), alert_down=alert_down)
        router.execute(_ctx(), _req(5, 5))  # its overrun alert fails and stays owed
        store.record_unsettled(owed(charge_due=False, event_due=True, event=event(event_id="e_bad")))
        end_claims(store)
        alert_down[0] = False
        sink = router._meter._event_sink

        def picky(e):
            if e["event_id"] == "e_bad":
                raise ValueError("rejected")
            sink(e)
        router._meter._event_sink = picky
        alerts.clear()
        router.execute(_ctx(), _req(5, 5))
        self.assertEqual(len(alerts), 2)  # its own alert, and the owed one past the rejected event
        self.assertEqual([(i.kind, i.event and i.event["event_id"]) for i in store.owed("t_a")], [("event", "e_bad")])

    def test_a_timeout_after_send_with_the_event_path_out_falls_back_and_owes_both_events(self) -> None:
        # Both attempts are charged and owed (same call id, own event ids); the fallback's answer is returned.
        from gateway import ModelRoute
        from test_plt_011_budget_store import _AutoCallerRouter, RegionalBudgetStores
        store, events, calls = self.store(), [], []
        meter = _regional_meter(events)
        meter._event_sink = lambda e: (_ for _ in ()).throw(ConnectionError("event sink down"))
        ok = _transport(5, 5)

        def first_times_out(route, req, ctx):
            calls.append(route.model_id)
            if len(calls) == 1:
                raise TimeoutError("no answer after send")
            return ok(route, req, ctx)
        chain = (ModelRoute(tier="mid", model_id="synthetic-mid", provider="synthetic"),
                 ModelRoute(tier="mid", model_id="synthetic-mid-b", provider="synthetic"))
        router = _AutoCallerRouter(meter=meter, routes={"mid": chain}, transport=first_times_out,
                                   budget_stores=RegionalBudgetStores({"r1": store}, lambda t: "r1"), hold_ttl_s=60,
                                   max_attempt_timeout_s=10, input_framing_tokens=0, alert_sink=lambda a: None)
        result = router.execute(_ctx(), _req(5, 5), call_id="call_f")
        self.assertEqual((result.output, result.attempts, len(calls)), ("ok:t_a", 2, 2))
        owed_events = [i.event for i in store.owed("t_a") if i.kind == "event"]
        self.assertEqual(({e["data"]["model_id"] for e in owed_events}, len({e["event_id"] for e in owed_events})),
                         ({"synthetic-mid", "synthetic-mid-b"}, 2))
        self.assertEqual(self.totals(store, ("tenant", "t_a", "t_a"))[0], [20, 20])  # the hold, then the reply


class CrashChargeAlertTests(StoreHooks, unittest.TestCase):
    """Slice C1b (migration 0006): a sent hold that `sweep` charges its estimate after its TTL owes one alert of that
    estimate, in the same step and claimed by nobody, so any process sends it; nothing else owes one."""

    def sent(self, store, cost: int = 40, tokens: int = 4):
        hold = store.reserve("t_a", layers(), cost_micro_usd=cost, tokens=tokens, attribution=WHO, ttl_s=60)
        mark(store, hold, "t_a")
        return hold

    def crash_alerts(self, store) -> list:
        return [(i.owed_id, i.alert) for i in store.owed("t_a") if i.kind == "estimate_charged"]

    def test_a_crash_charge_owes_one_alert_of_its_estimate_that_any_claim_may_send_once(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock)
        crashed = self.sent(store)
        unsent = store.reserve("t_a", layers(), cost_micro_usd=7, tokens=1, attribution=WHO, ttl_s=60)
        released = self.sent(store, cost=8)
        self.assertTrue(store.release(released.hold_id, tenant_id="t_a"))
        committed = self.sent(store, cost=9)
        store.commit(committed.hold_id, tenant_id="t_a", cost_micro_usd=9, tokens=4)
        clock.now += 61
        self.assertEqual(set(store.sweep()), {crashed.hold_id, unsent.hold_id})
        store.sweep()  # a second sweep charges nothing more, so owes nothing more
        self.assertEqual(self.crash_alerts(store), [
            (crashed.hold_id, OverrunAlert("estimate_charged", "t_a", crashed.hold_id, 40, 4, True))])
        self.assertEqual(sorted(i.kind for i in store.owed("t_a")), ["estimate_charged", "event"])
        # Its usage event too (migration 0010), under its own event id: the estimate, marked, naming the hold.
        (ev,) = store.claim_owed("t_a", claim="c_0", events_only=True)
        self.assertEqual((ev.owed_id, ev.event["data"]["hold_id"], ev.event["data"]["estimate"]),
                         (ev.event["event_id"], crashed.hold_id, True))
        self.assertEqual(store.ack_owed("t_a", "c_0", (ev.key,)), 1)
        self.assertEqual([i.key for i in store.owed("t_a")], [(crashed.hold_id, "estimate_charged")])
        (item,) = store.claim_owed("t_a", claim="c_1")  # unclaimed: the first claimer takes it
        self.assertEqual((item.key, item.tries), ((crashed.hold_id, "estimate_charged"), 1))
        self.assertEqual(store.claim_owed("t_a", claim="c_2"), ())
        self.assertEqual(store.ack_owed("t_a", "c_2", (item.key,)), 0)  # fenced by the claim
        self.assertEqual(store.ack_owed("t_b", "c_1", (item.key,)), 0)  # and by the tenant
        end_claims(store)
        (again,) = store.claim_owed("t_a", claim="c_3")  # a claimer that died is replaced when its lease ends
        self.assertEqual((again.key, again.tries), (item.key, 2))
        self.assertEqual(store.ack_owed("t_a", "c_1", (item.key,)), 0)  # the old claim clears nothing
        self.assertEqual(store.ack_owed("t_a", "c_3", (item.key,)), 1)
        self.assertEqual(store.owed("t_a"), ())
        self.assertEqual(self.totals(store, ("tenant", "t_a", "t_a"))[0], [49, 8])  # the estimate once, the commit

    def test_a_late_reply_after_a_crash_charge_owes_its_own_overrun_and_never_holds_the_crash_alert(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock)
        hold = self.sent(store)
        clock.now += 61
        store.sweep()
        outcome = store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=50, tokens=4, event=event(),
                               owed_by="c_1")
        self.assertEqual([(a.kind, a.overrun_cost_micro_usd, a.late) for a in outcome.alerts], [("overrun", 10, True)])
        self.assertTrue(outcome.owed_backlog)  # the crash alert is free, so this call sends it
        self.assertEqual(sorted(i.key[1] for i in store.owed("t_a")), ["estimate_charged", "event", "event", "overrun"])
        # The commit holds only its own items: the crash charge's alert and usage event (the estimate) stay free.
        free = sorted(store.claim_owed("t_a", claim="c_2"), key=lambda i: i.kind)
        self.assertEqual([(i.kind, i.alert and i.alert.overrun_cost_micro_usd) for i in free],
                         [("estimate_charged", 40), ("event", None)])
        self.assertEqual((free[1].owed_id, free[1].event["data"]["estimate"]), (free[1].event["event_id"], True))
        self.assertEqual(self.totals(store, ("tenant", "t_a", "t_a"))[0], [50, 4])  # corrected, never added

    def test_the_router_sends_a_crash_charge_alert_through_its_alert_sink_once(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock)
        hold = self.sent(store)
        clock.now += 61
        store.sweep()
        events, alerts = [], []
        router = _regional(_regional_meter(events), store, _transport(1, 1), alerts=alerts)
        self.assertEqual(router.deliver_owed(store, "t_a", events_only=True), 1)  # its usage event, not the alert
        self.assertEqual(router.deliver_owed(store), 1)
        self.assertEqual((alerts, [(e["data"]["hold_id"], e["data"]["estimate"]) for e in events]),
                         ([OverrunAlert("estimate_charged", "t_a", hold.hold_id, 40, 4, True)], [(hold.hold_id, True)]))
        self.assertEqual((router.deliver_owed(store), store.owed("t_a")), (0, ()))

    def test_an_alert_sink_that_fails_keeps_the_crash_alert_owed(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock)
        hold = self.sent(store)
        clock.now += 61
        store.sweep()
        router = _regional(_regional_meter([]), store, _transport(1, 1))
        router._alert_sink = lambda alert: (_ for _ in ()).throw(ConnectionError("alert sink down"))
        self.assertEqual(router.deliver_owed(store), 1)  # the usage event only
        self.assertEqual([i.key for i in store.owed("t_a")], [(hold.hold_id, "estimate_charged")])
        self.assertEqual([a.kind for a in router.undelivered_alerts()], ["estimate_charged"])


if __name__ == "__main__":
    unittest.main()
