"""PLT-011 slice B: unsettled charges and the tenant latch belong to the store, so every gateway process sees them.

An operation that could not be finished after dispatch is written down with its original operation id. Until it is
settled the store refuses that tenant's reservations (never another tenant's), and settling replays exactly that
operation, so the cost lands once. Every test that calls `self.store(` also runs on PostgreSQL
(`test_plt_011_postgres.py`); what only a shared database can show is in `test_plt_011_postgres_latch.py`.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_plt_011_budget_store import (  # noqa: E402
    FakeClock,
    StoreHooks,
    _ctx,
    _layer,
    _regional,
    _regional_meter,
    _req,
    _transport,
)
from gateway import (  # noqa: E402
    Attribution,
    BudgetRefusedError,
    BudgetStoreUnavailable,
    Spend,
)
from gateway.budget_store import TenantLatched, UnsettledCharge, new_op_id  # noqa: E402

WHO = Attribution("ag", "gr")
LAYERS = (_layer("platform", "platform", cost=1000), _layer("tenant", "t_a", cost=100))
LAYERS_B = (_layer("platform", "platform", cost=1000), _layer("tenant", "t_b", cost=100))
TENANT = ("tenant", "t_a", "t_a")


def owed(hold=None, cost: int = 50, tokens: int = 5, tenant: str = "t_a", **kw) -> UnsettledCharge:
    """The record of a failed commit of `hold`, or of a failed charge without a hold on LAYERS."""
    if hold is None:
        kw.setdefault("layers", LAYERS)
    return UnsettledCharge(kw.pop("charge_id", None) or new_op_id(), tenant, hold and hold.hold_id, cost, tokens,
                           Spend(hold.cost_micro_usd, hold.tokens) if hold else Spend(), attribution=WHO, **kw)


class UnsettledStoreTests(StoreHooks, unittest.TestCase):
    def reserve(self, store, tenant: str = "t_a", cost: int = 1):
        return store.reserve(tenant, LAYERS if tenant == "t_a" else LAYERS_B, cost_micro_usd=cost, tokens=1,
                             attribution=WHO, ttl_s=60)

    def sent(self, store, cost: int = 40):
        hold = store.reserve("t_a", LAYERS, cost_micro_usd=cost, tokens=4, attribution=WHO, ttl_s=60)
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        return hold

    def test_an_owed_event_latches_only_its_tenant_until_the_operator_lifts_it(self) -> None:
        store = self.store()
        c = owed(charge_due=False, event_due=True)
        store.record_unsettled(c)
        with self.assertRaises(TenantLatched):
            self.reserve(store)
        self.reserve(store, "t_b")  # another tenant is never stopped by it
        self.assertEqual(store.settle_unsettled("t_b"), ())  # nor can it see it
        self.assertFalse(store.mark_event_written("t_b", c.charge_id))  # nor lift it
        (seen,) = store.settle_unsettled("t_a")
        self.assertEqual((seen.charge_id, seen.stage, seen.cost_micro_usd), (c.charge_id, "meter", 50))
        with self.assertRaises(TenantLatched):
            self.reserve(store)
        self.assertTrue(store.mark_event_written("t_a", c.charge_id))
        self.assertFalse(store.mark_event_written("t_a", c.charge_id))
        self.reserve(store)
        self.assertEqual(self.totals(store, TENANT)[0], [0, 0])  # an owed event never charges anything

    def test_a_failed_commit_is_settled_once_with_its_original_id(self) -> None:
        store = self.store()
        hold = self.sent(store)
        store.record_unsettled(owed(hold))
        self.assertEqual(self.totals(store, TENANT), ([0, 0], [40, 4]))  # until settled the estimate counts
        self.assertEqual(store.settle_unsettled("t_a"), ())
        self.assertEqual(store.settle_unsettled("t_a"), ())
        self.assertEqual(self.totals(store, TENANT), ([50, 5], [0, 0]))
        self.assertEqual(store.attribution("t_a").committed_by_agent, {"ag": Spend(50, 5)})
        self.reserve(store)

    def test_the_next_reservation_settles_a_due_charge_first(self) -> None:
        store = self.store()
        store.record_unsettled(owed(self.sent(store)))
        self.reserve(store)  # any process's next reservation for the tenant replays the commit, then holds
        self.assertEqual(self.totals(store, TENANT), ([50, 5], [1, 1]))

    def test_a_charge_settled_after_the_sweep_charged_the_estimate_corrects_it(self) -> None:
        clock = FakeClock()
        store = self.store(clock=clock)
        hold = self.sent(store)
        store.record_unsettled(owed(hold))
        clock.now += 61
        store.sweep()  # the estimate is charged once
        self.assertEqual(self.totals(store, TENANT), ([40, 4], [0, 0]))
        self.assertEqual(store.settle_unsettled("t_a"), ())
        self.assertEqual(self.totals(store, TENANT), ([50, 5], [0, 0]))  # corrected to the actual, never added
        self.assertEqual(store.attribution("t_a").committed_by_agent, {"ag": Spend(50, 5)})

    def test_without_its_hold_record_a_charge_is_settled_only_within_the_estimate(self) -> None:
        store = self.store()
        within = UnsettledCharge(new_op_id(), "t_a", "hold_gone_1", 40, 4, Spend(40, 4), attribution=WHO)
        above = UnsettledCharge(new_op_id(), "t_a", "hold_gone_2", 41, 4, Spend(40, 4), attribution=WHO)
        for c in (within, above):
            store.record_unsettled(c)
        # The operation may have landed before its record was pruned: nothing is charged, an administrator decides.
        (left,) = store.settle_unsettled("t_a")
        self.assertEqual((left.charge_id, left.stage), (above.charge_id, "stuck"))
        with self.assertRaises(TenantLatched):
            self.reserve(store)
        self.assertEqual(store.attribution("t_a").committed_by_agent, {})

    def test_a_charge_without_a_hold_is_settled_once(self) -> None:
        store = self.store()
        store.record_unsettled(owed(cost=7, tokens=1, late=True))
        for _ in range(2):
            self.assertEqual(store.settle_unsettled("t_a"), ())
        self.assertEqual(self.totals(store, TENANT)[0], [7, 1])
        self.assertEqual(store.attribution("t_a").committed_by_agent, {"ag": Spend(7, 1)})

    def test_a_record_naming_another_tenants_hold_never_charges_that_tenant(self) -> None:
        store = self.store()
        hold = self.sent(store)
        store.record_unsettled(owed(hold, tenant="t_b"))
        with self.assertRaises(TenantLatched):  # only the tenant that recorded it is refused
            self.reserve(store, "t_b")
        self.assertEqual(store.settle_unsettled("t_a"), ())
        self.assertEqual(self.totals(store, TENANT), ([0, 0], [40, 4]))
        self.reserve(store)


class UnsettledRouterTests(StoreHooks, unittest.TestCase):
    def test_a_commit_with_an_unknown_outcome_is_counted_once(self) -> None:
        for landed in (False, True):
            with self.subTest(landed=landed):
                store = self.store()
                real, fail = store.commit, [True]

                def commit(hold_id, **kw):
                    if fail[0] and kw["tenant_id"] == "t_a":
                        if landed:
                            real(hold_id, **kw)  # it landed, and then its answer was lost
                        raise BudgetStoreUnavailable("budget store unavailable")
                    return real(hold_id, **kw)

                store.commit = commit
                events: list = []
                meter = _regional_meter(events)
                router, other = (_regional(meter, store, _transport(5, 5)) for _ in range(2))
                with self.assertRaises(BudgetRefusedError) as err:
                    router.execute(_ctx(), _req(5, 5), call_id="call_1")
                self.assertEqual((err.exception.reason, err.exception.reservation_released),
                                 ("meter_unavailable", False))
                self.assertEqual(len(events), 1)  # its usage event is written once, at once
                self.assertEqual(other.execute(_ctx("t_b"), _req(5, 5)).output, "ok:t_b")
                fail[0] = False
                self.assertEqual(other.execute(_ctx(), _req(5, 5)).output, "ok:t_a")  # settled first, once
                self.assertEqual(self.totals(store, TENANT)[0], [20, 20])
                self.assertEqual((len(events), other.unsettled_charges(store, "t_a")), (3, ()))


if __name__ == "__main__":
    unittest.main()
