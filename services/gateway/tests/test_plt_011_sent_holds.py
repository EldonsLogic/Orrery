"""PLT-011 slice A: a call that was sent is always counted (Q-923, partner 2026-12-20, option A).

The gateway marks a hold sent before it calls the provider. Past its TTL an unsent hold ends free; a sent one keeps
counting at its estimate until a commit corrects it to the actual cost or `sweep` charges the estimate once. Every test
that calls `self.store(` also runs on PostgreSQL (`test_plt_011_postgres.py`).
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_plt_011_budget_store import (  # noqa: E402
    ROUTES,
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
    BudgetPolicy,
    BudgetRefusedError,
    BudgetStoreUnavailable,
    HoldNotFound,
    ModelCallRefused,
    ProviderNotReached,
    ProviderResponse,
    Spend,
)

WHO = Attribution("ag", "gr")
LAYERS = (_layer("platform", "platform", cost=1000), _layer("tenant", "t_a", cost=100))
TENANT = ("tenant", "t_a", "t_a")


class SentHoldStoreTests(StoreHooks, unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()

    def held(self, store, cost: int = 40, ttl_s: float = 60, sent: bool = True):
        hold = store.reserve("t_a", LAYERS, cost_micro_usd=cost, tokens=4, attribution=WHO, ttl_s=ttl_s)
        if sent:
            store.mark_sent(hold.hold_id, tenant_id="t_a")
        return hold

    def test_a_sent_hold_past_its_ttl_is_charged_its_estimate_once_and_an_unsent_one_ends_free(self) -> None:
        store = self.store(clock=self.clock)
        sent, unsent = self.held(store), self.held(store, cost=30, sent=False)
        self.clock.now += 61
        # Before any sweep: the sent hold still counts (caps never depend on the sweep), the unsent one does not.
        with self.assertRaises(BudgetRefusedError):
            store.reserve("t_a", LAYERS, cost_micro_usd=61, tokens=0, attribution=WHO, ttl_s=60)
        self.assertEqual(self.totals(store, TENANT), ([0, 0], [40, 4]))
        self.assertEqual(store.attribution("t_a").held_by_agent, {"ag": Spend(40, 4)})
        self.assertEqual(set(store.sweep()) & {sent.hold_id}, {sent.hold_id})
        self.assertEqual(self.totals(store, TENANT), ([40, 4], [0, 0]))
        summary = store.attribution("t_a")
        held = {k: v for k, v in summary.held_by_agent.items() if v != Spend()}  # the local store keeps zero rows
        self.assertEqual((summary.committed_by_agent, summary.committed_by_grant, held),
                         ({"ag": Spend(40, 4)}, {"gr": Spend(40, 4)}, {}))
        store.sweep()  # a second sweep charges nothing more
        self.assertEqual(self.totals(store, TENANT), ([40, 4], [0, 0]))
        with self.assertRaises(HoldNotFound):
            store.mark_sent(sent.hold_id, tenant_id="t_a")  # ended: may not be sent

    def test_a_late_reply_corrects_the_estimate_and_never_adds_to_it(self) -> None:
        # (actual cost, swept before the reply) -> overrun only above the estimate of 40; spend is the actual cost.
        for actual, swept in ((25, True), (25, False), (70, True), (70, False), (40, True)):
            with self.subTest(actual=actual, swept=swept):
                store = self.store(clock=self.clock)
                hold = self.held(store)
                self.clock.now += 61
                if swept:
                    store.sweep()
                outcome = store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=actual, tokens=4)
                self.assertTrue(outcome.late)
                self.assertEqual((outcome.overrun_cost_micro_usd, outcome.overrun_tokens), (max(0, actual - 40), 0))
                self.assertEqual([a.kind for a in outcome.alerts], ["overrun"])  # a late reply always alerts
                self.assertEqual(self.totals(store, TENANT), ([actual, 4], [0, 0]))
                self.assertEqual(store.attribution("t_a").committed_by_grant, {"gr": Spend(actual, 4)})
                with self.assertRaises(HoldNotFound):  # a second commit is refused
                    store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=actual, tokens=4)
                store.sweep()
                self.assertEqual(self.totals(store, TENANT), ([actual, 4], [0, 0]))

    def test_mark_sent_is_refused_for_a_hold_that_may_not_be_sent(self) -> None:
        store = self.store(clock=self.clock)
        hold = self.held(store, sent=False)
        with self.assertRaises(HoldNotFound):
            store.mark_sent(hold.hold_id, tenant_id="t_b")  # another tenant's
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        store.mark_sent(hold.hold_id, tenant_id="t_a")  # a repeat is harmless
        self.assertTrue(store.release(hold.hold_id, tenant_id="t_a"))  # a sent hold can still end free (not reached)
        self.clock.now += 61
        store.sweep()
        self.assertEqual(self.totals(store, TENANT), ([0, 0], [0, 0]))
        for case in ("released", "expired unsent", "unknown"):
            with self.subTest(case=case), self.assertRaises(HoldNotFound):
                if case == "released":
                    other = self.held(store, sent=False)
                    store.release(other.hold_id, tenant_id="t_a")
                elif case == "expired unsent":
                    other = self.held(store, sent=False)
                    self.clock.now += 61
                else:
                    other = type(hold)("hold_unknown", "t_a", 1, 1, None)
                store.mark_sent(other.hold_id, tenant_id="t_a")

    def test_a_repeat_mark_past_the_ttl_answers_true(self) -> None:
        # #915 L2: the first mark landed but its reply was lost; the retry comes after the TTL and must not strand
        # the call. Nothing more is held or charged by the repeat.
        store = self.store(clock=self.clock)
        hold = self.held(store)
        self.clock.now += 61
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        self.assertEqual(self.totals(store, TENANT), ([0, 0], [40, 4]))
        store.sweep()
        self.assertEqual(self.totals(store, TENANT), ([40, 4], [0, 0]))

    def test_a_sent_hold_released_after_its_ttl_is_never_charged(self) -> None:
        # #915 change 3: the provider was not reached, and the release came after the TTL but before any sweep. The
        # repeat mark (a lost reply) lets the store see the TTL pass first.
        store = self.store(clock=self.clock)
        hold = self.held(store)
        self.clock.now += 61
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        self.assertTrue(store.release(hold.hold_id, tenant_id="t_a"))
        for _ in range(2):
            store.sweep()
            self.assertEqual(self.totals(store, TENANT), ([0, 0], [0, 0]))
        self.assertEqual(store.attribution("t_a").committed_by_agent, {})


class SentHoldRouterTests(StoreHooks, unittest.TestCase):
    def test_the_hold_is_marked_sent_before_the_provider_is_called(self) -> None:
        store = self.store()
        seen: list = []
        mark = store.mark_sent

        def spy(hold_id, *, tenant_id):
            seen.append("mark")
            return mark(hold_id, tenant_id=tenant_id)
        store.mark_sent = spy

        def provider(route, req, ctx):
            seen.append("send")
            return ProviderResponse(output="ok", input_tokens=5, output_tokens=5)
        _regional(_regional_meter(), store, provider).execute(_ctx(), _req(5, 5))
        self.assertEqual(seen, ["mark", "send"])

    def test_no_mark_no_call(self) -> None:
        # (what the mark does, does the release work) -> reservation_released in the refusal
        for mark_error, release_works, released in ((BudgetStoreUnavailable("down"), True, True),
                                                    (BudgetStoreUnavailable("down"), False, False),
                                                    (HoldNotFound("ended"), False, False)):
            with self.subTest(mark=type(mark_error).__name__, release_works=release_works):
                store = self.store()
                calls: list = []

                def broken(hold_id, *, tenant_id, error=mark_error):
                    raise error
                store.mark_sent = broken
                if not release_works:
                    store.release = broken
                with self.assertRaises(BudgetRefusedError) as err:
                    _regional(_regional_meter(), store, _transport(5, 5, calls)).execute(_ctx(), _req(5, 5))
                self.assertEqual((err.exception.reason, err.exception.reservation_released),
                                 ("meter_unavailable", released))
                self.assertEqual(calls, [])  # the provider was never called
                if release_works:
                    self.assertEqual(self.open_holds(store), 0)

    def test_a_mark_whose_answer_was_lost_is_not_reported_free(self) -> None:
        # Eldon's S1 on #915: the mark lands, its answer is lost, and the retry comes after the TTL and a sweep, which
        # charged the estimate. "Hold not found" then does not mean the hold ended free.
        clock = FakeClock()
        store = self.store(clock=clock)
        mark = store.mark_sent

        def lost_answer(hold_id, *, tenant_id):
            mark(hold_id, tenant_id=tenant_id)  # the mark lands
            clock.now += 61
            store.sweep()
            mark(hold_id, tenant_id=tenant_id)  # the retry: the real store raises HoldNotFound
        store.mark_sent = lost_answer
        calls: list = []
        meter = _regional_meter()
        meter.set_tenant_budget("t_a", BudgetPolicy(max_cost_micro_usd=1000))
        with self.assertRaises(BudgetRefusedError) as err:
            _regional(meter, store, _transport(5, 5, calls)).execute(_ctx(), _req(5, 5))
        self.assertIsInstance(err.exception.__cause__, HoldNotFound)
        self.assertEqual((err.exception.reason, err.exception.reservation_released), ("meter_unavailable", False))
        self.assertEqual(calls, [])  # the provider was never called
        ((spent, _), (held, _)) = self.totals(store, TENANT)
        self.assertGreater(spent, 0)  # the estimate was charged
        self.assertEqual(held, 0)

    def test_a_provider_not_reached_after_the_mark_ends_the_hold_free(self) -> None:
        store = self.store()

        def refused(route, req, ctx):
            raise ProviderNotReached("connection refused")
        meter = _regional_meter()
        meter.set_tenant_budget("t_a", BudgetPolicy(max_cost_micro_usd=1000))
        with self.assertRaises(Exception):
            _regional(meter, store, refused).execute(_ctx(), _req(5, 5))
        self.assertEqual(self.totals(store, TENANT), ([0, 0], [0, 0]))
        self.assertEqual(self.open_holds(store), 0)

    def test_not_reached_and_a_failed_release_is_not_reported_free(self) -> None:
        # #915 change 1: the hold was marked, so after its TTL it is charged its estimate; the caller must not be
        # told that nothing was charged.
        clock = FakeClock()
        store = self.store(clock=clock)

        def refused(route, req, ctx):
            raise ProviderNotReached("connection refused")

        def broken(hold_id, *, tenant_id):
            raise BudgetStoreUnavailable("down")
        release = store.release
        store.release = broken
        meter = _regional_meter()
        meter.set_tenant_budget("t_a", BudgetPolicy(max_cost_micro_usd=1000))
        with self.assertRaises(ModelCallRefused) as err:
            _regional(meter, store, refused).execute(_ctx(), _req(5, 5))
        self.assertFalse(err.exception.reservation_released)
        store.release = release
        (_, (held, _)) = self.totals(store, TENANT)
        self.assertGreater(held, 0)
        clock.now += 61
        store.sweep()
        self.assertEqual(self.totals(store, TENANT), ([held, 10], [0, 0]))  # the estimate is charged

    def test_a_failed_mark_after_a_sent_attempt_is_not_reported_free(self) -> None:
        # #915 change 1, second case: the first entry timed out after sending (charged), the second entry's mark fails.
        store = self.store()
        mark = store.mark_sent
        marks: list = []

        def second_fails(hold_id, *, tenant_id):
            marks.append(hold_id)
            if len(marks) > 1:
                raise BudgetStoreUnavailable("down")
            return mark(hold_id, tenant_id=tenant_id)
        store.mark_sent = second_fails
        calls: list = []

        def times_out(route, req, ctx):
            calls.append(route.model_id)
            raise TimeoutError("read timed out")
        router = _regional(_regional_meter(), store, times_out)
        router._routes = {"mid": (ROUTES["mid"], ROUTES["mid"])}  # a chain of two entries
        with self.assertRaises(BudgetRefusedError) as err:
            router.execute(_ctx(), _req(5, 5))
        self.assertEqual((err.exception.reason, err.exception.reservation_released), ("meter_unavailable", False))
        self.assertEqual((len(marks), len(calls)), (2, 1))  # the second entry was never sent


if __name__ == "__main__":
    unittest.main()
