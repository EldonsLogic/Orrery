"""PLT-011 slice B: unsettled charges and the tenant latch belong to the store, so every gateway process sees them.

An operation that could not be finished after dispatch is written down with its original operation id. Until it is
settled the store refuses that tenant's reservations (never another tenant's), and settling replays exactly that
operation, so the cost lands once. Every test that calls `self.store(` also runs on PostgreSQL
(`test_plt_011_postgres.py`); what only a shared database can show is in `test_plt_011_postgres_latch.py`.
"""
from __future__ import annotations

import dataclasses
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
    CallUsage,
    LocalBudgetStore,
    ModelCallRefused,
    ModelCallRequest,
    ProviderResponse,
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
        self.assertFalse(store.mark_event_written("t_b", c.charge_id, "e_hand"))  # nor lift it
        (seen,) = store.settle_unsettled("t_a")
        self.assertEqual((seen.charge_id, seen.stage, seen.cost_micro_usd), (c.charge_id, "meter", 50))
        with self.assertRaises(TenantLatched):
            self.reserve(store)
        self.assertTrue(store.mark_event_written("t_a", c.charge_id, "e_hand"))
        self.assertFalse(store.mark_event_written("t_a", c.charge_id, "e_hand"))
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


    # Fix round 1 of #971 (review c248).
    def test_a_commit_that_landed_and_lost_its_answer_is_settled_once_above_the_estimate(self) -> None:
        # L3: both stores keep the operation id, so the replay gets the first answer instead of a missing hold.
        store = self.store()
        hold = self.sent(store)
        op = new_op_id()
        store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=50, tokens=5, op_id=op)  # landed, answer lost
        store.record_unsettled(owed(hold, charge_id=op))
        self.assertEqual(store.settle_unsettled("t_a"), ())
        self.assertEqual(self.totals(store, TENANT), ([50, 5], [0, 0]))
        with self.assertRaises((ValueError, BudgetStoreUnavailable)):  # the same id with another amount
            store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=51, tokens=5, op_id=op)
        self.reserve(store)

    def test_the_event_is_kept_only_while_it_is_owed_and_a_repeat_does_not_depend_on_it(self) -> None:
        # M4: a stuck charge keeps its row, so what is stored with it can be read back.
        store = self.store()
        event = {"event_id": "e_1", "actor": {"id": "agent_x"}}
        paid = UnsettledCharge(new_op_id(), "t_a", "hold_gone_1", 41, 4, Spend(40, 4), attribution=WHO, event=event)
        store.record_unsettled(paid)
        owes = dataclasses.replace(paid, charge_id=new_op_id(), hold_id="hold_gone_2", event_due=True)
        store.record_unsettled(owes)
        left = {c.charge_id: c.event for c in store.settle_unsettled("t_a")}
        self.assertEqual(left, {paid.charge_id: None, owes.charge_id: event})
        self.assertTrue(store.mark_event_written("t_a", owes.charge_id, "e_hand"))
        store.record_unsettled(owes)  # a late repeat of the first record: no error, no new latch reason
        self.assertEqual(sorted((c.charge_id, c.event, c.event_due) for c in store.settle_unsettled("t_a")),
                         sorted([(paid.charge_id, None, False), (owes.charge_id, None, False)]))

    def test_each_latch_is_logged_once_with_ids_only(self) -> None:
        # M1: recorded, then the refused reservation once (not once per call); a new latch logs again.
        store = self.store()
        c = owed(cost=987_654, charge_due=False, event_due=True)
        with self.assertLogs("gateway", "ERROR") as logs:
            store.record_unsettled(c)
            for _ in range(3):
                with self.assertRaises(TenantLatched):
                    self.reserve(store)
        self.assertEqual([line.rsplit("reason=", 1)[1] for line in logs.output], ["recorded", "meter"])
        self.assertTrue(all(f"tenant=t_a charge={c.charge_id}" in line for line in logs.output))
        self.assertNotIn("987654", "".join(logs.output))
        store.mark_event_written("t_a", c.charge_id, "e_hand")
        self.reserve(store)
        self.assertNotIn("t_a", store._latch_log._told)  # cleared once a reservation goes through
        with self.assertLogs("gateway", "ERROR") as logs:
            store.record_unsettled(dataclasses.replace(c, charge_id=new_op_id()))
            with self.assertRaises(TenantLatched):
                self.reserve(store)
        self.assertEqual(len(logs.output), 2)
        owes = owed(charge_due=False, event_due=True, event={"event_id": "e_1", "tenant_id": "t_a"})
        with self.assertNoLogs("gateway", "ERROR"):  # an event owed in the store stops nobody: no latch line
            store.record_unsettled(owes)

    def test_settle_all_replays_the_due_charges_of_every_tenant_once(self) -> None:
        # PLT-011 part 4: the housekeeper's settle step, the same replay as settle_unsettled, for every tenant of the store.
        store = self.store()
        store.record_unsettled(owed(self.sent(store)))
        store.record_unsettled(owed(cost=7, tokens=1, tenant="t_b", layers=LAYERS_B, late=True))
        self.assertEqual(store.settle_all(10), ())
        self.assertEqual(store.settle_all(10), ())
        self.assertEqual(self.totals(store, TENANT), ([50, 5], [0, 0]))
        self.assertEqual(self.totals(store, ("tenant", "t_b", "t_b"))[0], [7, 1])
        self.assertEqual((store.backlog().charges_due, store.backlog().oldest_charge), (0, None))
        self.reserve(store)
        self.reserve(store, "t_b")

    def test_settle_all_takes_its_limit_of_tenants_and_leaves_a_stuck_charge_to_an_administrator(self) -> None:
        store = self.store()
        stuck = UnsettledCharge(new_op_id(), "t_a", "hold_gone", 41, 4, Spend(40, 4), attribution=WHO)
        store.record_unsettled(stuck)
        self.assertEqual([c.charge_id for c in store.settle_unsettled("t_a")], [stuck.charge_id])  # now stuck
        store.record_unsettled(owed(cost=7, tokens=1, tenant="t_b", layers=LAYERS_B))
        store.record_unsettled(owed(cost=3, tokens=1))
        for bad in (0, 1001, True, 2.0):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                store.settle_all(bad)
        # One tenant per call here, the one waiting longest (a stuck charge is never picked): t_b, written down first.
        self.assertEqual(store.settle_all(1), ())
        self.assertEqual((self.totals(store, ("tenant", "t_b", "t_b"))[0], store.backlog().charges_due), ([7, 1], 2))
        self.assertEqual([c.charge_id for c in store.settle_all(10)], [stuck.charge_id])
        self.assertEqual((self.totals(store, TENANT)[0], self.totals(store, ("tenant", "t_b", "t_b"))[0]),
                         ([3, 1], [7, 1]))
        backlog = store.backlog()
        self.assertEqual((backlog.charges_due, backlog.oldest_charge.item_id, backlog.oldest_charge.kind,
                          backlog.oldest_charge.tenant_id), (1, stuck.charge_id, "stuck", "t_a"))
        self.assertGreaterEqual(backlog.oldest_charge.age_s, 0)

    def test_the_backlog_names_the_oldest_due_charge_by_ids_only(self) -> None:
        store = self.store()
        first, second = owed(self.sent(store)), owed(cost=7, tokens=1, tenant="t_b", layers=LAYERS_B)
        store.record_unsettled(first)
        store.record_unsettled(second)
        store.record_unsettled(owed(cost=1, tokens=1, charge_due=False, event_due=True))  # its usage event is due
        backlog = store.backlog()
        self.assertEqual((backlog.charges_due, backlog.oldest_charge.item_id, backlog.oldest_charge.kind,
                          backlog.oldest_charge.tenant_id, backlog.oldest_charge.hold_id),
                         (3, first.charge_id, "commit", "t_a", None))
        self.assertEqual((backlog.owed, backlog.releases_due, backlog.oldest_release), (0, 0, None))

    def test_the_backlog_counts_a_charge_whose_usage_event_stays_due_after_it_lands(self) -> None:
        store = self.store()
        both = owed(self.sent(store), event_due=True)  # its usage event could not be built
        store.record_unsettled(both)
        self.assertEqual((store.backlog().charges_due, store.backlog().oldest_charge.kind), (1, "commit"))
        self.assertEqual([c.charge_id for c in store.settle_all(10)], [both.charge_id])  # the charge landed
        backlog = store.backlog()
        self.assertEqual((backlog.charges_due, backlog.oldest_charge.item_id, backlog.oldest_charge.kind,
                          backlog.oldest_charge.tenant_id), (1, both.charge_id, "meter", "t_a"))
        self.assertEqual(self.totals(store, TENANT)[0], [50, 5])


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


    def failing(self, store, name: str, times: int = 1):
        real, left = getattr(store, name), [times]

        def op(*args, **kw):
            if left[0] and (kw.get("tenant_id") or args[0]) == "t_a":
                left[0] -= 1
                raise BudgetStoreUnavailable("budget store unavailable")
            return real(*args, **kw)
        setattr(store, name, op)

    def test_a_failed_charge_without_a_hold_lands_on_every_layer(self) -> None:
        # L2: the record of a charge without a hold carries its layers, so the replay charges each one, not only
        # attribution. A zero-estimate `code` call that reports usage is such a charge.
        store = self.store()
        self.failing(store, "charge_unreserved")
        router = _regional(_regional_meter([]), store, _transport(3, 4))
        code = ModelCallRequest(tier="code", purpose="build", payload={})
        with self.assertRaises(BudgetRefusedError):
            router.execute(_ctx(), code)
        self.assertEqual(router.unsettled_charges(store, "t_a"), ())
        for key in (("platform",), TENANT):  # a `code` call costs nothing here: its tokens count
            with self.subTest(layer=key[0]):
                self.assertEqual(self.totals(store, key)[0], [0, 7])

    def test_a_failed_commit_owes_its_event_only_when_the_event_was_not_written(self) -> None:
        # L2: commit fails and the event is written: free once settled. Both fail: the event stays owed.
        for meter_fails in (False, True):
            with self.subTest(meter_fails=meter_fails):
                store = self.store()
                self.failing(store, "commit")
                events: list = []
                meter = _regional_meter(events)
                if meter_fails:
                    real_record, left = meter.record_call, [1]

                    def record_call(*args, **kw):
                        if left[0]:
                            left[0] -= 1
                            raise OSError("event sink down")
                        return real_record(*args, **kw)
                    meter.record_call = record_call
                router = _regional(meter, store, _transport(5, 5))
                with self.assertRaises(BudgetRefusedError):
                    router.execute(_ctx(), _req(5, 5))
                left_over = router.unsettled_charges(store, "t_a")
                self.assertEqual(left_over, ())  # slice C1: the store owes the event; it stops nobody
                self.assertEqual([i.kind for i in store.owed("t_a")], ["event"] if meter_fails else [])
                self.assertEqual(self.totals(store, TENANT)[0], [10, 10])  # the cost landed once either way


class RecordCallLatchTests(unittest.TestCase):
    def test_an_enforced_code_call_of_a_latched_tenant_is_refused(self) -> None:
        # L1: no hold for `code`, but the docstring promises a refusal, as the old code gave for every tier.
        events: list = []
        meter = _regional_meter(events)
        usage = CallUsage(model_id="synthetic-code", tier="code", purpose="build", input_tokens=3, output_tokens=0)
        meter.record_call(_ctx(), usage)
        meter.budget_store.record_unsettled(owed(charge_due=False, event_due=True))
        with self.assertRaises(BudgetRefusedError) as err:
            meter.record_call(_ctx(), usage)
        self.assertEqual((err.exception.reason, len(events)), ("meter_unavailable", 1))
        meter.record_call(_ctx("t_b"), usage)  # another tenant is not stopped
        meter.budget_store.settle_unsettled = lambda tenant_id: (_ for _ in ()).throw(BudgetStoreUnavailable("x"))
        with self.assertRaises(BudgetRefusedError):  # a store that cannot tell refuses too
            meter.record_call(_ctx("t_b"), usage)

    def test_an_enforced_code_call_of_a_tenant_with_an_owed_event_goes_on(self) -> None:
        # Fix round 1 of #988, Eldon's answer A: an event owed in the store (migration 0004) stops nobody.
        meter = _regional_meter([])
        usage = CallUsage(model_id="synthetic-code", tier="code", purpose="build", input_tokens=3, output_tokens=0)
        meter.budget_store.record_unsettled(owed(charge_due=False, event_due=True,
                                                 event={"event_id": "e_1", "tenant_id": "t_a"}))
        meter.record_call(_ctx(), usage)

    def test_a_failed_unenforced_charge_keeps_its_layers_for_the_replay(self) -> None:
        # L2: `record_call` without a hold writes the layers into the record, so the replay charges each one.
        meter = _regional_meter([])
        store = meter.budget_store
        real, left = store.charge_unreserved, [1]

        def charge(*args, **kw):
            if left[0]:
                left[0] -= 1
                raise BudgetStoreUnavailable("budget store unavailable")
            return real(*args, **kw)
        store.charge_unreserved = charge
        usage = CallUsage(model_id="synthetic-mid", tier="mid", purpose="agent", input_tokens=3, output_tokens=0)
        meter.record_call(_ctx(), usage, enforce_budget=False)
        self.assertEqual(store.settle_unsettled("t_a"), ())
        for key in (("platform",), TENANT):
            self.assertEqual(store._layers[key].spent[1], 3)

    def test_an_operation_still_due_keeps_its_answer_past_the_memory_bound(self) -> None:
        # L3: the in-process store prunes old operation ids, never one whose charge is still due.
        store = LocalBudgetStore(max_released_holds=1)
        hold = store.reserve("t_a", LAYERS, cost_micro_usd=40, tokens=4, attribution=WHO, ttl_s=60)
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=50, tokens=5, op_id="op_a")
        store.record_unsettled(owed(hold, charge_id="op_a"))
        store.charge_unreserved("t_b", LAYERS_B, cost_micro_usd=1, tokens=1, attribution=WHO, op_id="op_b")
        store.charge_unreserved("t_b", LAYERS_B, cost_micro_usd=1, tokens=1, attribution=WHO, op_id="op_c")
        self.assertEqual(store.settle_unsettled("t_a"), ())  # not stuck: the first answer was kept


class UnstorableTextTests(unittest.TestCase):
    def test_a_nul_or_a_lone_surrogate_is_refused_before_anything_is_reserved_or_sent(self) -> None:
        # M2: PostgreSQL could never store them, so they are refused at the first check.
        for field in ("tool", "prompt_version", "audit_id", "agent_id"):
            for bad in ("a\x00b", "a\ud800b"):
                with self.subTest(field=field, bad=repr(bad)):
                    calls: list = []
                    store = LocalBudgetStore()
                    router = _regional(_regional_meter([]), store, _transport(1, 1, calls))
                    with self.assertRaises(ModelCallRefused) as err:
                        router.execute(_ctx(), dataclasses.replace(_req(5, 5), **{field: bad}))
                    self.assertEqual((err.exception.code, calls), ("invalid_request", []))
                    self.assertEqual(store.attribution("t_a").held_by_agent, {})
        # After dispatch: a provider model id with a NUL is an unusable reply, charged at the hold once, no content.
        events: list = []
        store = LocalBudgetStore()
        router = _regional(_regional_meter(events), store,
                           lambda route, req, ctx: ProviderResponse("x", 1, 1, model_id="m\x00"))
        with self.assertRaises(ModelCallRefused) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertEqual((err.exception.reservation_released, len(events)), (False, 1))
        self.assertEqual((store._layers[TENANT].spent, router.unsettled_charges(store, "t_a")), ([10, 10], ()))
        calls = []
        router = _regional(_regional_meter([]), store, _transport(1, 1, calls))
        for bad in ("c\x00", "c\udfff"):
            with self.assertRaises(ModelCallRefused):
                router.execute(_ctx(), _req(5, 5), call_id=bad)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
