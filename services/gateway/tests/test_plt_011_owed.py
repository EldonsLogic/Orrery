"""PLT-011 slice C1: usage events and alerts that are owed (migration 0004) are kept by the store in the same step as
the charge that owes them, claimed for a while by whoever sends them, and cleared only by that claim. Every test that
calls `self.store(` also runs on PostgreSQL (`test_plt_011_postgres.py`); killed processes and two processes at once
are in `test_plt_011_postgres_owed.py`.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_plt_011_budget_store import StoreHooks, _ctx, _layer, _regional, _regional_meter, _req, _transport  # noqa
from test_plt_011_shared_latch import WHO, owed  # noqa: E402
from gateway import BudgetRefusedError, BudgetStoreUnavailable, LocalBudgetStore  # noqa: E402
from gateway.budget_store import TenantLatched  # noqa: E402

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
        store.mark_sent(hold.hold_id, tenant_id=tenant)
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
        end_claims(store)
        self.assertTrue(store.commit(self.sent(store).hold_id, tenant_id="t_a", cost_micro_usd=40, tokens=4,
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

    def test_an_event_recorded_with_an_unsettled_charge_is_owed_and_no_longer_latches(self) -> None:
        store = self.store()
        c = owed(charge_due=False, event_due=True, event=event())
        store.record_unsettled(c)
        self.sent(store)  # not latched
        store.record_unsettled(c)  # a repeat of the record
        (item,) = store.claim_owed("t_a", claim="c_1")
        self.assertEqual((item.owed_id, item.event["event_id"]), (c.charge_id, "e_1"))
        store.ack_owed("t_a", "c_1", (item.key,))
        store.record_unsettled(c)  # a late repeat after delivery never owes it again
        self.assertEqual(store.owed("t_a"), ())
        stray = owed(charge_due=False, event_due=True, event=event("t_b"))  # not this tenant's: a person decides
        store.record_unsettled(stray)
        with self.assertRaises(TenantLatched):
            self.sent(store)
        self.assertEqual(store.owed("t_a"), ())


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
        end_claims(store)
        down[0] = False
        self.assertEqual(router.deliver_owed(store), 1)
        self.assertEqual(([a.kind for a in alerts], router.deliver_owed(store)), (["overrun"], 0))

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
        with self.assertRaises(BudgetRefusedError):  # content withheld, as before
            router.execute(_ctx(), _req(5, 5))
        (item,) = store.owed("t_a")
        down[0] = False
        end_claims(store)
        router.execute(_ctx(), _req(5, 5))  # the next call of the tenant sends what is owed
        self.assertEqual([e["event_id"] for e in events][-1:], [item.event["event_id"]])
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


if __name__ == "__main__":
    unittest.main()
