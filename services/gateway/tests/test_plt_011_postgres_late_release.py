"""PLT-011 part 4 on PostgreSQL (migration 0008).

A release that ends after its hold was charged its estimate keeps the amount and a trace, once per hold, never pruned;
an administrator ends one due release by hand, with who, why and when, and the gateway's login cannot; the settle step
replays the due charges of every tenant of the region through `settle_due`, so a charge lands once, also with two
housekeepers and the tenant's own call at the same moment; the alarm read counts due charges; migration 0008 and a
gateway beside a database of the other version. The tests that run on both stores are in
`test_plt_011_shared_latch.py`. Without a server every test is skipped; with REQUIRE_PG_TESTS=1 (CI) that is an error.
"""
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plt_011_pg as pg  # noqa: E402
import test_plt_011_postgres as base  # noqa: E402  (its classes are not imported here, so they do not run twice)
from test_plt_011_budget_store import _regional, _regional_meter, _transport  # noqa: E402
from test_plt_011_postgres_release import due_row, fail_updates_of, hold_lock, rows  # noqa: E402
from gateway import BudgetStoreUnavailable, Spend  # noqa: E402
from gateway import budget_postgres  # noqa: E402
from gateway.budget_store import UnsettledCharge, new_op_id  # noqa: E402
from gateway.housekeeper import BudgetHousekeeper, HousekeeperConfig  # noqa: E402

CONFIG = dict(interval_s=10.0, owed_alarm_s=300.0, release_alarm_s=300.0, stale_alarm_s=600.0, delivery_limit=1000,
              delivery_deadline_s=30.0, max_backoff_s=80.0, charge_alarm_s=300.0, settle_limit=100)
LAYERS = {"t_a": (pg.layer("tenant", "t_a", cost=10_000),), "t_b": (pg.layer("tenant", "t_b", cost=10_000),)}
WRITE_OFF = "SELECT gateway_budget.write_off_release($1, $2, $3, $4)"


def setUpModule() -> None:
    base.setUpModule()


def tearDownModule() -> None:
    base.tearDownModule()


def db() -> pg.Database:
    return base.DB


def spent(tenant: str) -> list[int]:
    (row,) = db().admin("SELECT coalesce(sum(spent_cost), 0)::bigint, coalesce(sum(spent_tokens), 0)::bigint "
                        "FROM gateway_budget.layer WHERE kind = 'tenant' AND layer_id = $1", tenant)
    return [row[0], row[1]]


def backdate_finished(days: int = 100) -> None:
    """Every finished row finished `days` ago, past the trigger, as time passing would do."""
    db().admin("BEGIN; SET LOCAL session_replication_role = replica; UPDATE gateway_budget.unsettled SET "
               f"finished_at = now() - interval '{days} days' WHERE finished_at IS NOT NULL; COMMIT", script=True)


def traces(hold_id: str) -> list[tuple]:
    return rows("SELECT u.release_end, u.est_cost, u.est_tokens, u.agent_id, u.grant_id, u.charged_at = h.ended_at, "
                "u.release_due "
                "FROM gateway_budget.unsettled u LEFT JOIN gateway_budget.hold h USING (hold_id) "
                "WHERE u.hold_id = $1 AND u.charged_at IS NOT NULL", hold_id)


class Case(base.PgCase):
    def sent(self, store, tenant: str = "t_a", cost: int = 10, ttl_s: float = 600):
        hold = self.hold(store, layers=LAYERS[tenant], cost=cost, tenant=tenant, ttl_s=ttl_s)
        pg.mark(store, hold, tenant)
        return hold

    def charged(self, store, tenant: str = "t_a", cost: int = 10) -> str:
        hold = self.sent(store, tenant, cost)
        db().advance(700)
        self.assertIn(hold.hold_id, store.sweep())  # charged its estimate
        return hold.hold_id

    def due_commit(self, store, tenant: str = "t_a", cost: int = 30) -> UnsettledCharge:
        hold = self.sent(store, tenant)
        charge = UnsettledCharge(new_op_id(), tenant, hold.hold_id, cost, 2, Spend(10, 1))
        store.record_unsettled(charge)
        return charge


class LateReleaseTests(Case):
    def test_a_release_written_down_after_the_charge_keeps_the_amount_and_a_trace(self) -> None:
        store = self.open()
        hold_id = self.charged(store, cost=10)
        op = new_op_id()
        self.assertFalse(store._write_release(op, "t_a", hold_id, 2.0))
        self.assertEqual(traces(hold_id), [("too_late", 10, 1, "ag", "gr", True, False)])
        self.assertEqual(rows("SELECT charge_id, cost, tokens FROM gateway_budget.unsettled"), [(op, 0, 0)])
        self.assertEqual(spent("t_a"), [10, 1])  # the trace changes no amount: nothing is given back here

    def test_the_gateways_own_release_after_the_charge_keeps_one_trace_per_hold(self) -> None:
        store = self.open()
        hold_id = self.charged(store, cost=10)
        self.assertFalse(store.release(hold_id, tenant_id="t_a"))
        self.assertFalse(store.release(hold_id, tenant_id="t_a"))
        self.assertEqual(rows("SELECT count(*) FROM gateway_budget.unsettled WHERE hold_id = $1", hold_id), [(1,)])
        self.assertFalse(store._write_release(new_op_id(), "t_a", hold_id, 2.0))
        self.assertEqual(traces(hold_id), [("too_late", 10, 1, "ag", "gr", True, False)])
        open_hold = self.hold(store, layers=LAYERS["t_a"])
        self.assertTrue(store.release(open_hold.hold_id, tenant_id="t_a"))
        unsent = self.hold(store, layers=LAYERS["t_a"])
        db().advance(700)
        store.sweep()  # ends the unsent hold free
        self.assertFalse(store.release(unsent.hold_id, tenant_id="t_a"))
        self.assertEqual(rows("SELECT count(*) FROM gateway_budget.unsettled WHERE hold_id <> $1", hold_id), [(0,)])

    def test_a_release_naming_another_rows_operation_id_never_changes_that_row(self) -> None:
        # The login names the operation id itself (Q-922): a trace is written only on a row of the same hold.
        store = self.open()
        first = self.charged(store, cost=10)
        store.release(first, tenant_id="t_a")  # traced
        untraced = new_op_id()
        store._write_release(untraced, "t_a", first, 2.0)  # ends too_late, no second trace for the same hold
        other = self.sent(store, cost=20)
        db().advance(700)
        store.sweep()
        db().admin("SELECT * FROM gateway_budget.release_hold('r1', $1, 't_a', $2)", other.hold_id, untraced)
        self.assertEqual(rows("SELECT hold_id, est_cost, charged_at FROM gateway_budget.unsettled WHERE charge_id = $1",
                              untraced), [(first, 0, None)])
        self.assertEqual(traces(other.hold_id), [])

    def test_a_release_with_an_empty_operation_id_writes_no_row(self) -> None:
        store = self.open()
        hold_id = self.charged(store)
        for op in ("", None):
            with self.subTest(op=op):
                self.assertEqual(db().admin("SELECT * FROM gateway_budget.release_hold('r1', $1, 't_a', $2)", hold_id,
                                            op)[0][0], False)
        self.assertEqual(rows("SELECT count(*) FROM gateway_budget.unsettled"), [(0,)])

    def test_sweep_never_prunes_a_trace_and_still_prunes_other_finished_rows(self) -> None:
        store = self.open()
        hold_id = self.charged(store)
        late, landed = new_op_id(), new_op_id()
        store._write_release(late, "t_a", hold_id, 2.0)
        store._write_release(landed, "t_a", self.hold(store, layers=LAYERS["t_a"]).hold_id, 2.0)
        db().admin("DELETE FROM gateway_budget.owed")  # its alert delivered: only the trace can keep the row
        backdate_finished()
        db().admin("UPDATE gateway_budget.hold SET ended_at = now() - interval '2 hours' WHERE state <> 'open'")
        store.sweep()
        self.assertEqual(rows("SELECT charge_id, release_end FROM gateway_budget.unsettled"), [(late, "too_late")])
        self.assertEqual(rows("SELECT count(*) FROM gateway_budget.hold"), [(0,)])  # the hold record is gone

    def test_a_hold_whose_record_is_gone_ends_missing_with_no_amount(self) -> None:
        store = self.open()
        hold_id = self.charged(store)
        db().admin("UPDATE gateway_budget.hold SET ended_at = now() - interval '2 hours'")
        store.sweep()
        op = new_op_id()
        store._write_release(op, "t_a", hold_id, 2.0)
        self.assertEqual(rows("SELECT release_end, est_cost, est_tokens, charged_at FROM gateway_budget.unsettled"),
                         [("missing", 0, 0, None)])


class WriteOffReleaseTests(Case):
    def test_an_administrator_ends_one_due_release_and_its_open_hold_ends_free(self) -> None:
        # Q-1040: a call that never left costs nothing, so the hold ends as its release would have.
        store = self.open()
        hold = self.sent(store, cost=10)
        op = new_op_id()
        due_row(op, "t_a", hold.hold_id)
        self.assertEqual(store.backlog().releases_due, 1)
        self.assertEqual(db().admin(WRITE_OFF, "r1", op, "ops on call", "the release keeps failing")[0][0], "released")
        self.assertEqual(rows("SELECT release_due, release_end, written_off_by, written_off_reason, "
                              "written_off_at IS NOT NULL, written_off_login = session_user::text, "
                              "finished_at IS NOT NULL, charged_at FROM gateway_budget.unsettled"),
                         [(False, "written_off", "ops on call", "the release keeps failing", True, True, True, None)])
        self.assertEqual(store.backlog().releases_due, 0)  # the alarm stops for it
        self.assertEqual(rows("SELECT u.est_cost, u.est_tokens, u.agent_id IS NOT DISTINCT FROM h.agent_id, "
                              "u.grant_id IS NOT DISTINCT FROM h.grant_id FROM gateway_budget.unsettled u "
                              "JOIN gateway_budget.hold h USING (hold_id)"),
                         [(10, 1, True, True)])  # what the hold kept, for the record
        self.assertEqual(rows("SELECT state, op_id FROM gateway_budget.hold"), [("released", op)])
        self.assertEqual(db().totals("tenant", "t_a", "t_a"), ([0, 0], [0, 0]))  # no longer counted
        self.assertEqual(db().admin("SELECT * FROM gateway_budget.release_hold('r1', $1, 't_a', $2)", hold.hold_id,
                                    op)[0][0], True)  # a repeat of that release answers released
        self.assertEqual(db().admin(WRITE_OFF, "r1", op, "ops", "again")[0][0], "not_due")
        self.assertFalse(store._write_release(op, "t_a", hold.hold_id, 2.0))  # a repeat never brings it back
        self.assertEqual(rows("SELECT release_end, written_off_by FROM gateway_budget.unsettled"),
                         [("written_off", "ops on call")])
        db().advance(700)
        self.assertEqual(store.sweep(), ())  # never charged at its TTL
        self.assertEqual((spent("t_a"), rows("SELECT count(*) FROM gateway_budget.owed")), ([0, 0], [(0,)]))
        backdate_finished()
        store.sweep()
        self.assertEqual(rows("SELECT count(*) FROM gateway_budget.unsettled"), [(1,)])  # the decision is kept

    def test_it_refuses_an_open_hold_whose_charge_or_owed_item_shows_the_call_left(self) -> None:
        import asyncpg

        store = self.open()
        for left in ("owed", "charge"):  # a recorded charge latches the tenant: last
            with self.subTest(left=left):
                hold = self.sent(store, cost=10)
                op = new_op_id()
                due_row(op, "t_a", hold.hold_id)
                if left == "charge":
                    store.record_unsettled(UnsettledCharge(new_op_id(), "t_a", hold.hold_id, 30, 2, Spend(10, 1)))
                else:
                    db().admin("INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, over_cost, over_tokens, "
                               "late) VALUES ($1, 'overrun', 't_a', 1, 0, false)", hold.hold_id)
                with self.assertRaises(asyncpg.ObjectNotInPrerequisiteStateError):
                    db().admin(WRITE_OFF, "r1", op, "ops", "why")
                self.assertEqual(rows("SELECT state FROM gateway_budget.hold WHERE hold_id = $1", hold.hold_id),
                                 [("open",)])
                self.assertEqual(rows("SELECT release_due, written_off_at FROM gateway_budget.unsettled "
                                      "WHERE charge_id = $1", op), [(True, None)])

    def test_a_hold_already_charged_keeps_its_charge_and_one_trace(self) -> None:
        # Q-1042: nothing is given back; the row keeps the trace once per hold (finding 2).
        store = self.open()
        hold_id = self.charged(store, cost=10)
        op = new_op_id()
        due_row(op, "t_a", hold_id)
        self.assertEqual(db().admin(WRITE_OFF, "r1", op, "ops", "why")[0][0], "charged")
        self.assertEqual(rows("SELECT u.release_end, u.est_cost, u.charged_at = h.ended_at FROM gateway_budget.unsettled "
                              "u JOIN gateway_budget.hold h USING (hold_id)"), [("written_off", 10, True)])
        self.assertEqual(spent("t_a"), [10, 1])
        self.assertFalse(store.release(hold_id, tenant_id="t_a"))  # the gateway's own release: no second row
        self.assertEqual(rows("SELECT count(*), count(charged_at) FROM gateway_budget.unsettled"), [(1, 1)])
        other = self.charged(store, cost=10)
        self.assertFalse(store.release(other, tenant_id="t_a"))  # traced first by the gateway's own release
        op2 = new_op_id()
        due_row(op2, "t_a", other)
        self.assertEqual(db().admin(WRITE_OFF, "r1", op2, "ops", "why")[0][0], "charged")
        self.assertEqual(rows("SELECT count(charged_at) FROM gateway_budget.unsettled WHERE hold_id = $1", other),
                         [(1,)])  # never traced twice
        self.assertEqual(spent("t_a"), [20, 2])

    def test_it_answers_ended_missing_released_and_not_due(self) -> None:
        store = self.open()
        committed = self.sent(store)
        store.commit(committed.hold_id, tenant_id="t_a", cost_micro_usd=5, tokens=1, op_id=new_op_id())
        landed = self.sent(store)
        ops = {name: new_op_id() for name in ("ended", "missing", "released", "never")}
        due_row(ops["ended"], "t_a", committed.hold_id)
        due_row(ops["missing"], "t_a", "hold_gone")
        due_row(ops["released"], "t_a", landed.hold_id)
        db().admin("SELECT * FROM gateway_budget.release_hold('r1', $1, 't_a', $2)", landed.hold_id, ops["released"])
        for name, op in ops.items():
            with self.subTest(name=name):
                self.assertEqual(db().admin(WRITE_OFF, "r1", op, "ops", "why")[0][0],
                                 "not_due" if name == "never" else name)
        self.assertEqual(rows("SELECT count(*) FROM gateway_budget.unsettled WHERE release_end = 'written_off'"), [(3,)])
        self.assertEqual(spent("t_a"), [5, 1])

    def test_a_trace_needs_a_late_or_written_off_release(self) -> None:
        import asyncpg

        store = self.open()
        op = new_op_id()
        due_row(op, "t_a", self.sent(store).hold_id)
        for change in ("release_due = false, charged_at = now()",
                       "release_due = false, release_end = 'released', charged_at = now()"):
            with self.subTest(change=change), self.assertRaises(asyncpg.CheckViolationError):
                db().admin(f"UPDATE gateway_budget.unsettled SET {change}")

    def test_it_needs_who_why_and_the_region_and_the_gateway_login_cannot_run_it(self) -> None:
        import asyncpg

        store = self.open()
        op = new_op_id()
        due_row(op, "t_a", self.sent(store).hold_id)
        for who, why in (("", "why"), ("ops", " "), (None, "why"), ("   ", "why")):
            with self.subTest(who=who, why=why), self.assertRaisesRegex(asyncpg.RaiseError, "who decided and why"):
                db().admin(WRITE_OFF, "r1", op, who, why)
        with self.assertRaises(asyncpg.RaiseError):
            db().admin(WRITE_OFF, "r2", op, "ops", "why")

        async def as_login() -> None:
            conn = await asyncpg.connect(**db().login(), ssl=False)
            try:
                await conn.fetch(WRITE_OFF, "r1", op, "ops", "why")
            finally:
                await conn.close()
        with self.assertRaises(asyncpg.InsufficientPrivilegeError):
            asyncio.run(as_login())
        self.assertEqual(rows("SELECT release_due FROM gateway_budget.unsettled"), [(True,)])
        with self.assertRaises(asyncpg.CheckViolationError):  # never ended by hand without who, why and when
            db().admin("UPDATE gateway_budget.unsettled SET release_due = false, release_end = 'written_off'")
        self.assertEqual(rows("SELECT has_function_privilege('gateway_budget_runtime', "
                              "'gateway_budget.write_off_release(text, text, text, text)', 'EXECUTE')"), [(False,)])

    def test_a_release_that_lands_at_the_same_moment_is_not_written_off(self) -> None:
        store = self.open()
        op = new_op_id()
        due_row(op, "t_a", self.sent(store).hold_id)

        async def race() -> str:
            lander, admin, watch = await db().connect(), await db().connect(), await db().connect()
            try:
                tx = lander.transaction()
                await tx.start()
                await lander.execute("UPDATE gateway_budget.unsettled SET release_due = false, release_end = "
                                     "'released' WHERE charge_id = $1", op)
                write_off = asyncio.ensure_future(admin.fetchval(WRITE_OFF, "r1", op, "ops", "why"))
                end = time.monotonic() + 20
                while not await watch.fetchval("SELECT count(*) > 0 FROM pg_stat_activity WHERE datname = $1 AND "
                                               "wait_event_type = 'Lock'", db().name):
                    self.assertLess(time.monotonic(), end)
                    await asyncio.sleep(0.02)
                await tx.commit()
                return await write_off
            finally:
                for conn in (lander, admin, watch):
                    await conn.close()
        self.assertEqual(asyncio.run(race()), "not_due")
        self.assertEqual(rows("SELECT release_end, written_off_at FROM gateway_budget.unsettled"), [("released", None)])


class WriteOffRaceTests(Case):
    """The step by hand against a live sweep, a live commit of the same hold and a second step, two connections each,
    both orders, each held open by a transaction (no sleep decides the order): never both free and charged, and a
    wait ends in an answer, never a deadlock."""

    def setUp(self) -> None:
        super().setUp()
        self.deadlocks = db().admin("SELECT deadlocks FROM pg_stat_database WHERE datname = $1", db().name)[0][0]

    def tearDown(self) -> None:
        self.assertEqual(db().admin("SELECT deadlocks FROM pg_stat_database WHERE datname = $1", db().name)[0][0],
                         self.deadlocks)
        super().tearDown()

    async def waiting(self, watch) -> None:
        end = time.monotonic() + 20
        while not await watch.fetchval("SELECT count(*) > 0 FROM pg_stat_activity WHERE datname = $1 AND "
                                       "wait_event_type = 'Lock'", db().name):
            self.assertLess(time.monotonic(), end)
            await asyncio.sleep(0.02)

    async def refused_at_once(self, admin, op: str) -> None:
        import asyncpg

        await admin.execute("SET lock_timeout = '10s'")  # a step that waited would fail only after this
        began = time.monotonic()
        with self.assertRaises(asyncpg.LockNotAvailableError):  # 55P03: never waits for the hold
            await admin.fetchval(WRITE_OFF, "r1", op, "ops", "why")
        self.assertLess(time.monotonic() - began, 3.0)

    def test_a_live_sweep_that_charged_first_refuses_the_step_at_once_then_it_answers_charged(self) -> None:
        store = self.open()
        hold = self.sent(store, cost=10)
        db().advance(700)
        op = new_op_id()

        async def race() -> str:
            sweeper, admin = await db().connect(), await db().connect()
            try:
                tx = sweeper.transaction()
                await tx.start()
                charged = await sweeper.fetch("SELECT * FROM gateway_budget.sweep('r1', interval '1 hour', "
                                              "interval '90 days')")
                self.assertEqual([r[0] for r in charged], [hold.hold_id])
                await admin.execute(  # written down while the sweep still holds the hold, as due_row does
                    "INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, "
                    "est_tokens, late, charge_due, event_due, release_due) "
                    "VALUES ($1, 't_a', $2, 0, 0, 0, 0, false, false, false, true)", op, hold.hold_id)
                await self.refused_at_once(admin, op)
                await tx.commit()
                return await admin.fetchval(WRITE_OFF, "r1", op, "ops", "why")
            finally:
                for conn in (sweeper, admin):
                    await conn.close()
        self.assertEqual(asyncio.run(race()), "charged")
        self.assertEqual((spent("t_a"), len(traces(hold.hold_id))), ([10, 1], 1))

    def test_a_live_step_keeps_a_sweep_from_charging_its_hold(self) -> None:
        store = self.open()
        hold = self.sent(store, cost=10)
        op = new_op_id()
        due_row(op, "t_a", hold.hold_id)
        db().advance(700)

        async def race() -> str:
            admin = await db().connect()
            try:
                tx = admin.transaction()
                await tx.start()
                outcome = await admin.fetchval(WRITE_OFF, "r1", op, "ops", "why")
                self.assertEqual(store.sweep(), ())  # skips the row and the hold, never waits
                await tx.commit()
                return outcome
            finally:
                await admin.close()
        self.assertEqual(asyncio.run(race()), "released")
        self.assertEqual(store.sweep(), ())
        self.assertEqual((spent("t_a"), rows("SELECT state FROM gateway_budget.hold"),
                          rows("SELECT count(*) FROM gateway_budget.owed")), ([0, 0], [("released",)], [(0,)]))

    def test_a_live_commit_first_refuses_the_step_at_once_then_it_answers_ended(self) -> None:
        store = self.open()
        hold = self.sent(store, cost=10)
        op = new_op_id()
        due_row(op, "t_a", hold.hold_id)

        async def race() -> str:
            committer, admin = await db().connect(), await db().connect()
            try:
                tx = committer.transaction()
                await tx.start()
                status = await committer.fetchval("SELECT status FROM gateway_budget.commit_hold('r1', $1, 't_a', "
                                                  "'op_commit', 30, 2)", hold.hold_id)
                self.assertEqual(status, "ok")
                await self.refused_at_once(admin, op)
                await tx.commit()
                return await admin.fetchval(WRITE_OFF, "r1", op, "ops", "why")
            finally:
                for conn in (committer, admin):
                    await conn.close()
        self.assertEqual(asyncio.run(race()), "ended")
        self.assertEqual(spent("t_a"), [30, 2])  # charged once, never also freed

    def test_a_live_step_first_leaves_a_commit_nothing_to_charge(self) -> None:
        store = self.open()
        hold = self.sent(store, cost=10)
        op = new_op_id()
        due_row(op, "t_a", hold.hold_id)

        async def race() -> tuple[str, str]:
            admin, committer, watch = await db().connect(), await db().connect(), await db().connect()
            try:
                tx = admin.transaction()
                await tx.start()
                outcome = await admin.fetchval(WRITE_OFF, "r1", op, "ops", "why")
                commit = asyncio.ensure_future(committer.fetchval(
                    "SELECT status FROM gateway_budget.commit_hold('r1', $1, 't_a', 'op_commit', 30, 2)",
                    hold.hold_id))
                await self.waiting(watch)  # the commit waits for the hold
                await tx.commit()
                return outcome, await commit
            finally:
                for conn in (admin, committer, watch):
                    await conn.close()
        self.assertEqual(asyncio.run(race()), ("released", "not_found"))
        self.assertEqual((spent("t_a"), rows("SELECT state FROM gateway_budget.hold")), ([0, 0], [("released",)]))

    def test_two_steps_at_once_one_ends_it_and_the_other_answers_not_due(self) -> None:
        store = self.open()
        hold = self.sent(store, cost=10)
        op = new_op_id()
        due_row(op, "t_a", hold.hold_id)

        async def race() -> tuple[str, str]:
            first, second, watch = await db().connect(), await db().connect(), await db().connect()
            try:
                tx = first.transaction()
                await tx.start()
                one = await first.fetchval(WRITE_OFF, "r1", op, "first", "why")
                other = asyncio.ensure_future(second.fetchval(WRITE_OFF, "r1", op, "second", "why"))
                await self.waiting(watch)  # the second waits for the release row
                await tx.commit()
                return one, await other
            finally:
                for conn in (first, second, watch):
                    await conn.close()
        self.assertEqual(asyncio.run(race()), ("released", "not_due"))
        self.assertEqual(rows("SELECT written_off_by FROM gateway_budget.unsettled"), [("first",)])
        self.assertEqual(rows("SELECT state, op_id FROM gateway_budget.hold"), [("released", op)])


class SettleAllTests(Case):
    def test_two_housekeepers_and_the_tenants_own_call_at_once_land_each_charge_once(self) -> None:
        stores = [self.open() for _ in range(3)]
        costs = {"t_a": 0, "t_b": 0}
        for tenant in ("t_a", "t_b"):
            for i in range(4):
                costs[tenant] += self.due_commit(stores[0], tenant, cost=30 + i).cost_micro_usd
        (deadlocks,) = db().admin("SELECT deadlocks FROM pg_stat_database WHERE datname = $1", db().name)[0]
        barrier, errors = threading.Barrier(3), []

        def run(call) -> None:
            try:
                barrier.wait(10)
                call()
            except Exception as exc:  # noqa: BLE001  (collected and asserted below)
                errors.append(exc)
        threads = [threading.Thread(target=run, args=(lambda: stores[0].settle_all(10),)),
                   threading.Thread(target=run, args=(lambda: stores[1].settle_all(10),)),
                   threading.Thread(target=run, args=(lambda: stores[2].settle_unsettled("t_a"),))]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        self.assertEqual(errors, [])
        self.assertEqual(stores[2].settle_all(10), ())
        self.assertEqual((spent("t_a"), spent("t_b")), ([costs["t_a"], 8], [costs["t_b"], 8]))
        self.assertEqual(db().unsettled("charge_due"), 0)
        self.assertEqual(db().admin("SELECT deadlocks FROM pg_stat_database WHERE datname = $1", db().name)[0][0],
                         deadlocks)

    def test_a_shared_layer_two_housekeepers_and_a_new_call_of_the_tenant_land_each_charge_once(self) -> None:
        both = {t: (pg.layer("platform", "platform", 10**9), pg.layer("tenant", t, 10**9)) for t in ("t_a", "t_b")}
        stores = [self.open() for _ in range(3)]
        total = 0
        for tenant in ("t_a", "t_b"):
            for i in range(3):
                hold = self.hold(stores[0], layers=both[tenant], tenant=tenant)
                pg.mark(stores[0], hold, tenant)
                stores[0].record_unsettled(UnsettledCharge(new_op_id(), tenant, hold.hold_id, 30 + i, 2, Spend(10, 1)))
                total += 30 + i
        (deadlocks,) = db().admin("SELECT deadlocks FROM pg_stat_database WHERE datname = $1", db().name)[0]
        barrier, errors, new = threading.Barrier(3), [], []

        def run(call) -> None:
            try:
                barrier.wait(10)
                call()
            except Exception as exc:  # noqa: BLE001  (collected and asserted below)
                errors.append(exc)
        threads = [threading.Thread(target=run, args=(lambda: stores[0].settle_all(10),)),
                   threading.Thread(target=run, args=(lambda: stores[1].settle_all(10),)),
                   threading.Thread(target=run, args=(lambda: new.append(
                       self.hold(stores[2], layers=both["t_a"], tenant="t_a", cost=5)),))]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        self.assertEqual(errors, [])
        self.assertEqual(len(new), 1)  # the tenant's own call replayed its charges and was served
        self.assertEqual(stores[2].settle_all(10), ())
        self.assertEqual(db().unsettled("charge_due"), 0)
        (platform,) = db().admin("SELECT spent_cost, spent_tokens FROM gateway_budget.layer WHERE kind = 'platform'")
        self.assertEqual((tuple(platform), spent("t_a"), spent("t_b")), ((total, 12), [93, 6], [93, 6]))
        self.assertEqual(db().admin("SELECT deadlocks FROM pg_stat_database WHERE datname = $1", db().name)[0][0],
                         deadlocks)

    def test_a_charge_that_landed_with_its_answer_lost_is_not_charged_again(self) -> None:
        store = self.open()
        hold = self.sent(store)
        op = new_op_id()
        store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=30, tokens=2, op_id=op)
        store.record_unsettled(UnsettledCharge(op, "t_a", hold.hold_id, 30, 2, Spend(10, 1)))
        self.assertEqual(db().unsettled("charge_due"), 1)
        self.assertEqual(store.settle_all(10), ())
        self.assertEqual((spent("t_a"), db().unsettled("charge_due")), ([30, 2], 0))

    def test_one_tenants_failing_charge_never_stops_the_next(self) -> None:
        store = self.open()
        a, b = self.due_commit(store, "t_a"), self.due_commit(store, "t_b")
        self.addCleanup(fail_updates_of(a.hold_id))
        with self.assertLogs(level=logging.WARNING):
            left = store.settle_all(10)
        self.assertEqual([c.charge_id for c in left], [a.charge_id])
        self.assertEqual((spent("t_a"), spent("t_b")), ([0, 0], [30, 2]))

    def test_a_replay_that_fails_is_logged_by_class_and_the_next_tenant_is_tried(self) -> None:
        store = self.open()
        self.due_commit(store, "t_a")
        self.due_commit(store, "t_b")
        real = store._settle

        def settle(tenant, deadline_s=None):
            if tenant == "t_a":
                raise BudgetStoreUnavailable("out for t_a")
            return real(tenant, deadline_s)
        with mock.patch.object(store, "_settle", side_effect=settle), \
                self.assertLogs("gateway.budget_postgres", logging.WARNING) as logs:
            self.assertEqual(store.settle_all(10), ())
        self.assertEqual(spent("t_b"), [30, 2])
        self.assertIn("tenant=t_a error=BudgetStoreUnavailable", "\n".join(logs.output))
        self.assertNotIn("out for t_a", "\n".join(logs.output))
        with mock.patch.object(store, "_settle", side_effect=BudgetStoreUnavailable("out")), \
                self.assertLogs("gateway.budget_postgres", logging.WARNING), \
                self.assertRaises(BudgetStoreUnavailable):
            store.settle_all(10)  # every replay failed: the step fails and backs off

    def test_a_tenant_whose_replay_waits_for_a_lock_never_holds_up_the_others(self) -> None:
        # One attempt per tenant, and a tenant that failed goes last on the next pass, so it never takes the whole step.
        store = self.open(attempt_timeout_s=0.4, deadline_s=0.8, settle_deadline_s=5.0)
        a = self.due_commit(store, "t_a")
        self.due_commit(store, "t_b")
        db().admin("UPDATE gateway_budget.unsettled SET recorded_at = recorded_at - interval '1 minute' "
                   "WHERE charge_id = $1", a.charge_id)  # t_a is listed first
        with hold_lock(a.hold_id):
            began = time.monotonic()
            with self.assertLogs("gateway.budget_postgres", logging.WARNING) as logs:
                self.assertEqual(store.settle_all(10), ())  # t_a fails within one attempt; t_b still lands
            self.assertLess(time.monotonic() - began, 3.0)
            self.assertIn("tenant=t_a error=BudgetStoreUnavailable", "\n".join(logs.output))
            self.assertEqual(spent("t_b"), [30, 2])
            self.due_commit(store, "t_b")
            db().wait_quiet()  # a cut-short attempt of t_a may still wait on the server: its rows would be skipped
            self.assertEqual(store.settle_all(1), ())  # t_a, listed first, now goes last: t_b lands
            self.assertEqual(spent("t_b"), [60, 4])
            db().wait_quiet()  # a cut-short attempt of t_a may still wait on the server: its rows would be skipped
            with self.assertLogs("gateway.budget_postgres", logging.WARNING), \
                    self.assertRaises(BudgetStoreUnavailable):
                store.settle_all(10)  # every replay tried failed: the step fails and backs off
        self.assertEqual(store.settle_all(10), ())
        self.assertEqual((spent("t_a"), db().unsettled("charge_due")), ([30, 2], 0))

    def test_a_step_that_ran_out_of_time_after_only_failed_replays_fails(self) -> None:
        store = self.open(attempt_timeout_s=0.4, deadline_s=0.8)
        a = self.due_commit(store, "t_a")
        self.due_commit(store, "t_b")
        db().admin("UPDATE gateway_budget.unsettled SET recorded_at = recorded_at - interval '1 minute' "
                   "WHERE charge_id = $1", a.charge_id)  # t_a is listed first
        store._settle_s = 0.1  # t_b is not started after t_a's attempt
        with hold_lock(a.hold_id), self.assertLogs("gateway.budget_postgres", logging.WARNING), \
                self.assertRaises(BudgetStoreUnavailable):
            store.settle_all(10)
        self.assertEqual(db().unsettled("charge_due"), 2)

    def test_no_tenant_is_started_after_the_settle_deadline(self) -> None:
        store = self.open()
        self.due_commit(store, "t_a")
        store._settle_s = 0
        self.assertEqual(store.settle_all(10), ())
        self.assertEqual(db().unsettled("charge_due"), 1)

    def test_charges_this_process_kept_are_written_down_before_the_replay(self) -> None:
        store = self.open()
        hold = self.sent(store, "t_b")
        charge = UnsettledCharge(new_op_id(), "t_b", hold.hold_id, 30, 2, Spend(10, 1))
        store._pending[charge.charge_id] = charge  # as while the database was out
        self.assertEqual(store.settle_all(10), ())
        self.assertEqual((spent("t_b"), store._pending), ([30, 2], {}))

    def test_due_tenants_lists_the_longest_waiting_first_and_never_a_stuck_charge(self) -> None:
        import asyncpg

        store = self.open()
        a, b = self.due_commit(store, "t_a"), self.due_commit(store, "t_b")
        db().admin("UPDATE gateway_budget.unsettled SET tried_at = now() WHERE charge_id = $1", a.charge_id)
        stuck = UnsettledCharge(new_op_id(), "t_c", "hold_gone", 41, 1, Spend(40, 1))
        store.record_unsettled(stuck)
        db().admin("UPDATE gateway_budget.unsettled SET hold_missing = true WHERE charge_id = $1", stuck.charge_id)
        listed = "SELECT * FROM gateway_budget.due_tenants($1, $2)"
        self.assertEqual(rows(listed, "r1", 10), [("t_b",), ("t_a",)])
        self.assertEqual(rows(listed, "r1", 1), [("t_b",)])
        for bad in (0, 1001, None):
            with self.subTest(bad=bad), self.assertRaises(asyncpg.PostgresError):
                db().admin(listed, "r1", bad)
        with self.assertRaises(asyncpg.RaiseError):
            db().admin(listed, "r2", 10)
        store.region = "r2"
        with self.assertRaises(BudgetStoreUnavailable):
            store.settle_all(10)

    def test_due_tenants_reaches_every_tenant_however_many_rows_one_has(self) -> None:
        db().admin("INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, "
                   "est_tokens, late, charge_due, event_due) SELECT 'c_' || i, 't_a', 'h_' || i, 1, 1, 1, 1, false, "
                   "true, false FROM generate_series(1, 1100) i")
        db().admin("INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, "
                   "est_tokens, late, charge_due, event_due) VALUES ('c_b', 't_b', 'h_b', 1, 1, 1, 1, false, true, "
                   "false)")
        self.assertEqual(rows("SELECT * FROM gateway_budget.due_tenants('r1', 10)"), [("t_a",), ("t_b",)])

    def test_due_tenants_skips_a_tenant_whose_due_rows_a_replay_holds_and_never_waits(self) -> None:
        import asyncpg

        store = self.open()
        self.due_commit(store, "t_a")
        self.due_commit(store, "t_b")

        async def listed() -> list:
            conn = await db().connect()
            try:
                await conn.execute("SET lock_timeout = '2s'")
                return [r[0] for r in await conn.fetch("SELECT * FROM gateway_budget.due_tenants('r1', 10)")]
            finally:
                await conn.close()
        with pg.LayerLock(db(), "", "SELECT FROM gateway_budget.unsettled WHERE tenant_id = 't_a' FOR UPDATE"):
            try:
                self.assertEqual(asyncio.run(listed()), ["t_b"])
            except asyncpg.LockNotAvailableError:
                self.fail("due_tenants waited for a replay's rows")

    def test_a_listed_tenant_twice_or_too_many_fails_closed(self) -> None:
        store = self.open()
        real = store._db.call
        for answer in ([("t_a",), ("t_a",)], [(f"t_{i}",) for i in range(12)]):
            def call(op, sql, args, deadline_s, answer=answer):
                return answer if op == "due_tenants" else real(op, sql, args, deadline_s)
            with self.subTest(n=len(answer)), mock.patch.object(store._db, "call", side_effect=call), \
                    self.assertRaises(BudgetStoreUnavailable):
                store.settle_all(10)  # each replay itself would succeed: only the list is odd

    def test_the_step_takes_its_limit_however_many_failed_tenants_widen_the_list(self) -> None:
        store = self.open()
        self.due_commit(store, "t_a")
        self.due_commit(store, "t_b")
        store._settle_failed = {"t_gone"}  # failed on an earlier pass and no longer listed: it asks for one more
        self.assertEqual(store.settle_all(1), ())
        self.assertEqual(db().unsettled("charge_due"), 1)  # one tenant only
        self.assertEqual(store._settle_failed, set())  # a tenant no longer listed is not kept

    def test_any_failure_of_one_tenant_is_logged_by_class_and_the_next_is_tried(self) -> None:
        store = self.open()
        self.due_commit(store, "t_a")
        self.due_commit(store, "t_b")
        real = store._settle

        def settle(tenant, deadline_s=None):
            if tenant == "t_a":
                raise ValueError("a row that cannot be read")
            return real(tenant, deadline_s)
        with mock.patch.object(store, "_settle", side_effect=settle), \
                self.assertLogs("gateway.budget_postgres", logging.WARNING) as logs:
            self.assertEqual(store.settle_all(10), ())
        self.assertEqual((spent("t_b"), store._settle_failed), ([30, 2], {"t_a"}))
        self.assertIn("tenant=t_a error=ValueError", "\n".join(logs.output))
        self.assertNotIn("cannot be read", "\n".join(logs.output))

    def test_the_alarm_read_counts_due_charges_and_names_the_oldest_by_ids_only(self) -> None:
        store = self.open()
        a = self.due_commit(store, "t_a")
        stuck = UnsettledCharge(new_op_id(), "t_b", "hold_gone", 987_654, 1, Spend(40, 1))
        store.record_unsettled(stuck)
        db().admin("UPDATE gateway_budget.unsettled SET hold_missing = true, recorded_at = now() - interval '200 s' "
                   "WHERE charge_id = $1", stuck.charge_id)
        backlog = store.backlog()
        self.assertEqual((backlog.charges_due, backlog.oldest_charge.item_id, backlog.oldest_charge.kind,
                          backlog.oldest_charge.tenant_id), (2, stuck.charge_id, "stuck", "t_b"))
        self.assertAlmostEqual(backlog.oldest_charge.age_s, 200, delta=30)
        db().admin("UPDATE gateway_budget.unsettled SET recorded_at = now() + interval '1 hour'")
        self.assertEqual(store.backlog().oldest_charge.age_s, 0)  # a clock step back never gives a negative age
        self.assertEqual(store.settle_all(10), ())  # t_a lands; a stuck charge is never replayed here
        self.assertEqual((store.backlog().charges_due, store.backlog().oldest_charge.item_id), (1, stuck.charge_id))
        self.assertEqual(db().unsettled(f"charge_due AND charge_id = '{a.charge_id}'"), 0)

    def test_an_odd_alarm_read_fails_closed(self) -> None:
        store = self.open()
        good = {"owed": 0, "owed_age_s": None, "owed_id": None, "owed_kind": None, "owed_tenant": None,
                "releases_due": 0, "release_age_s": None, "release_op": None, "release_hold": None,
                "release_tenant": None, "charges_due": 0, "due_age_s": None, "due_charge": None, "due_tenant": None,
                "due_stage": None}
        for odd in ({"charges_due": 1}, {"due_charge": "op", "due_tenant": "t_a", "due_age_s": 1.0,
                                         "due_stage": "commit"}, {"charges_due": 1, "due_charge": "op", "due_tenant": "t",
                                                                  "due_age_s": 1.0, "due_stage": "landed"}):
            with self.subTest(odd=odd), mock.patch.object(store._db, "call", return_value=[{**good, **odd}]), \
                    self.assertRaises(BudgetStoreUnavailable):
                store.backlog()
        missing = {k: v for k, v in good.items() if k != "charges_due"}  # a database of version 7
        with mock.patch.object(store._db, "call", return_value=[missing]), self.assertRaises(BudgetStoreUnavailable):
            store.backlog()

    def test_the_housekeeper_settles_and_raises_the_charge_alarm_by_ids_only(self) -> None:
        store = self.open()
        a = self.due_commit(store, "t_a")
        stuck = UnsettledCharge(new_op_id(), "t_b", "hold_gone", 987_654, 1, Spend(40, 1))
        store.record_unsettled(stuck)
        db().admin("UPDATE gateway_budget.unsettled SET hold_missing = true, recorded_at = now() - interval '400 s' "
                   "WHERE charge_id = $1", stuck.charge_id)
        keeper = BudgetHousekeeper(_regional(_regional_meter([]), store, _transport(1, 1)), HousekeeperConfig(**CONFIG))
        self.addCleanup(keeper.stop, 5)
        with self.assertLogs("gateway.housekeeper", logging.ERROR) as logs:
            self.assertEqual(keeper.run_once("r1"), ())
        (line,) = logs.output
        self.assertIn(f"charge due old: region=r1 charge={stuck.charge_id} tenant=t_b stage=stuck", line)
        self.assertNotIn("987654", line)
        self.assertEqual((spent("t_a"), db().unsettled(f"charge_due AND charge_id = '{a.charge_id}'")), ([30, 2], 0))


class KeptReleaseSweepTests(Case):
    """The housekeeper's sweep and the releases this process kept: each is tried once, and a pass that could not write
    down every kept release charges nothing; what ends that wait is tested here too."""

    def kept(self, store, n: int = 3) -> list:
        holds = [self.sent(store, cost=10) for _ in range(n)]
        for i, hold in enumerate(holds):
            store._releases[f"op_k{i}"] = ("t_a", hold.hold_id)
        db().advance(700)  # past their TTL
        return holds

    def failing(self, store, ops: set, probe_fails: bool = False, times: int | None = None):
        real, count = store._db.call, {"n": 0}

        def call(op, sql, args, deadline_s):
            if op == "record_release" and args[1] in ops and (times is None or count["n"] < times):
                count["n"] += 1
                raise BudgetStoreUnavailable("budget store unavailable")
            if op == "probe" and probe_fails:
                raise BudgetStoreUnavailable("budget store unavailable")
            return real(op, sql, args, deadline_s)
        return mock.patch.object(store._db, "call", side_effect=call)

    def test_each_kept_release_is_tried_once_and_a_pass_that_leaves_one_kept_charges_nothing(self) -> None:
        store = self.open()
        crash = self.sent(store, cost=7)  # a crash charge with no release (reserved first: a reservation writes)
        holds = self.kept(store)
        with self.failing(store, {"op_k0"}, times=1), \
                self.assertLogs("gateway.budget_postgres", logging.WARNING) as logs, \
                self.assertRaises(BudgetStoreUnavailable):
            store.sweep()
        self.assertEqual(list(store._releases), ["op_k0"])  # the other two were written down
        self.assertEqual((spent("t_a"), rows("SELECT count(*) FROM gateway_budget.owed")), ([0, 0], [(0,)]))
        line = [o for o in logs.output if "charged nothing" in o][0]
        self.assertIn(f"region=r1 kept=1 tenant=t_a hold={holds[0].hold_id}", line)
        self.assertEqual(store.sweep(), (crash.hold_id,))  # now written: only the crash hold is charged
        self.assertEqual(spent("t_a"), [7, 1])
        self.assertEqual({s for (s,) in rows("SELECT state FROM gateway_budget.hold WHERE hold_id <> $1",
                                             crash.hold_id)}, {"released"})

    def test_a_reservation_still_stops_at_its_first_failed_write(self) -> None:
        store = self.open()
        self.kept(store, 2)
        with self.failing(store, {"op_k0", "op_k1"}):
            store._flush_releases("t_a", 5.0, 20)
            self.assertEqual(list(store._release_tried_on_call), ["op_k0"])  # one tried
            store._flush_releases("t_a", 5.0, 20)  # the next starts at the other one
        self.assertEqual(list(store._release_tried_on_call), ["op_k0", "op_k1"])
        self.assertEqual(sorted(store._releases), ["op_k0", "op_k1"])

    def test_a_release_written_later_leaves_neither_turn_order(self) -> None:
        store = self.open()
        self.kept(store, 1)
        with self.failing(store, {"op_k0"}):
            store._flush_releases("t_a", 5.0, 20)  # a reservation's try fails
            store._flush_releases(None, 5.0, 20, every=True)  # and the sweep's
        self.assertEqual((list(store._release_tried_on_call), list(store._release_tried)), (["op_k0"], ["op_k0"]))
        store._flush_releases("t_a", 5.0, 20)  # written now
        self.assertEqual((store._releases, store._release_tried_on_call, store._release_tried), ({}, {}, {}))

    def test_a_release_refused_for_its_content_never_holds_the_charge_back(self) -> None:
        store = self.open()
        crash = self.sent(store, cost=7)
        store._releases["op_other"] = ("t_b", crash.hold_id)  # another tenant's hold: refused, dropped, logged
        db().advance(700)
        with self.assertLogs("gateway.budget_postgres", logging.ERROR):
            self.assertEqual(store.sweep(), (crash.hold_id,))
        self.assertEqual(store._releases, {})

    def test_a_release_that_keeps_failing_while_the_database_takes_writes_goes_on_at_the_third_counted_sweep(self) -> None:
        store = self.open()
        (hold,) = self.kept(store, 1)
        with self.failing(store, {"op_k0"}):
            for _ in range(2):
                with self.assertLogs("gateway.budget_postgres", logging.WARNING), \
                        self.assertRaises(BudgetStoreUnavailable):
                    store.sweep()
            self.assertEqual(spent("t_a"), [0, 0])
            with self.assertLogs("gateway.budget_postgres", logging.ERROR) as logs:
                self.assertEqual(store.sweep(), (hold.hold_id,))  # the third goes on: the usual rule at its TTL
        self.assertIn(f"budget sweep goes on with releases still kept in this process: region=r1 kept=1 tenant=t_a "
                      f"hold={hold.hold_id} sweeps=3", "\n".join(logs.output))
        self.assertEqual((spent("t_a"), list(store._releases), store._release_waits["op_k0"][0]),
                         ([10, 1], ["op_k0"], 0))
        store.sweep()
        self.assertEqual(store._releases, {})  # written down: too late, with a trace
        self.assertEqual(len(traces(hold.hold_id)), 1)

    def test_an_outage_never_uses_up_the_waits(self) -> None:
        store = self.open()
        (hold,) = self.kept(store, 1)
        with self.failing(store, {"op_k0"}, probe_fails=True):
            for _ in range(5):
                with self.assertLogs("gateway.budget_postgres", logging.WARNING), \
                        self.assertRaises(BudgetStoreUnavailable):
                    store.sweep()
        self.assertEqual((store._release_waits, spent("t_a")), ({}, [0, 0]))
        self.assertEqual(store.sweep(), ())  # back: written down, the hold ends free
        self.assertEqual((rows("SELECT state FROM gateway_budget.hold"), spent("t_a")), ([("released",)], [0, 0]))

    def test_a_latched_tenants_kept_release_is_written_and_the_charge_goes_on(self) -> None:
        store = self.open()
        hold, crash = self.sent(store, cost=10), self.sent(store, "t_b", cost=7)
        self.due_commit(store, "t_a")  # the tenant is latched
        store._releases["op_k0"] = ("t_a", hold.hold_id)
        db().advance(700)
        self.assertIn(crash.hold_id, store.sweep())
        self.assertEqual((store._releases, rows("SELECT state FROM gateway_budget.hold WHERE hold_id = $1",
                                                hold.hold_id)), ({}, [("released",)]))
        self.assertEqual(spent("t_b"), [7, 1])

    def test_the_housekeeper_step_fails_while_a_release_is_kept_and_logs_ids_only(self) -> None:
        store = self.open()
        self.kept(store, 1)
        keeper = BudgetHousekeeper(_regional(_regional_meter([]), store, _transport(1, 1)), HousekeeperConfig(**CONFIG))
        self.addCleanup(keeper.stop, 5)
        with self.failing(store, {"op_k0"}), self.assertLogs("gateway", logging.WARNING) as logs:
            self.assertEqual(keeper.run_once("r1"), ("sweep",))
        self.assertIn("step=sweep error=BudgetStoreUnavailable", "\n".join(logs.output))
        self.assertEqual(spent("t_a"), [0, 0])


class VersionTests(Case):
    def database(self, migrations: int) -> tuple[str, dict]:
        name = f"plt011_m8_{migrations}_{os.getpid()}"
        user, password = f"{name}_gw", os.urandom(8).hex()
        self.addCleanup(db().admin, f"DROP ROLE IF EXISTS {user}", database="postgres")
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        for migration in pg.MIGRATIONS[:migrations]:
            db().admin(migration.read_text(encoding="utf-8"), database=name, script=True)
        db().admin("INSERT INTO gateway_budget.store_region (region) VALUES ('r1')", database=name)
        db().admin(f"CREATE ROLE {user} LOGIN PASSWORD '{password}' IN ROLE gateway_budget_runtime", database=name)
        db().admin(f"GRANT CONNECT ON DATABASE {name} TO {user}", database=name)
        return name, {**db().login(), "database": name, "user": user, "password": password}

    def test_migration_0008_runs_on_version_7_only_and_again_after_a_break(self) -> None:
        import asyncpg

        name = f"plt011_m8v_{os.getpid()}"
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        texts = [m.read_text(encoding="utf-8") for m in pg.MIGRATIONS[:8]]
        for text in texts[:6]:
            db().admin(text, database=name, script=True)
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 7"):
            db().admin(texts[7], database=name, script=True)
        db().admin(texts[6], database=name, script=True)
        state = ("SELECT (SELECT version FROM gateway_budget.schema_version), "
                 "to_regprocedure('gateway_budget.due_tenants(text, integer)') IS NOT NULL")

        async def broken() -> None:  # the whole file but its COMMIT, then the connection is lost
            conn = await db().connect(name)
            try:
                await conn.execute(texts[7].replace("COMMIT;", ""))
            finally:
                conn.terminate()
        asyncio.run(broken())
        self.assertEqual(tuple(db().admin(state, database=name)[0]), (7, False))
        db().admin(texts[7], database=name, script=True)
        self.assertEqual(tuple(db().admin(state, database=name)[0]), (8, True))
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 7"):
            db().admin(texts[7], database=name, script=True)

    def test_the_new_functions_pin_their_search_path_and_only_the_list_is_granted(self) -> None:
        functions = rows("SELECT p.proname, p.prosecdef, p.proconfig, "
                         "has_function_privilege('gateway_budget_runtime', p.oid, 'EXECUTE'), "
                         "EXISTS (SELECT FROM aclexplode(p.proacl) a WHERE a.grantee = 0) FROM pg_proc p "
                         "WHERE p.pronamespace = 'gateway_budget'::regnamespace AND p.proname IN "
                         "('due_tenants', 'backlog_age', 'write_off_release', 'release_hold', 'settle_releases', "
                         "'sweep', 'trace_too_late') ORDER BY 1")
        path = ["search_path=pg_catalog, gateway_budget, pg_temp"]
        self.assertEqual(functions, [
            ("backlog_age", True, path, True, False), ("due_tenants", True, path, True, False),
            ("release_hold", True, path, True, False), ("settle_releases", False, path, False, False),
            ("sweep", True, path, True, False), ("trace_too_late", False, path, False, False),
            ("write_off_release", False, path, False, False)])

    def test_a_version_8_gateway_on_a_version_7_database_serves_calls_and_only_settle_and_alarm_fail(self) -> None:
        with pg.version_9():  # as the gateway of that version (no event kept at the mark)
            name, login = self.database(7)
            store = self.open(connect_args=lambda: login)
            hold = self.hold(store, layers=LAYERS["t_a"])
            pg.mark(store, hold, "t_a")
            store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=5, tokens=1, op_id=new_op_id())
            now = [1000.0]
            keeper = BudgetHousekeeper(_regional(_regional_meter([]), store, _transport(1, 1)),
                                       HousekeeperConfig(**CONFIG), clock=lambda: now[0])
            self.addCleanup(keeper.stop, 5)
            with self.assertLogs("gateway.housekeeper", logging.WARNING):
                self.assertEqual(keeper.run_once("r1"), ("settle", "backlog"))

    def test_a_version_7_gateway_refuses_a_version_8_database(self) -> None:
        with mock.patch.object(budget_postgres, "_ROLE_CHECK",
                               budget_postgres._ROLE_CHECK.replace(", 'due_tenants'", "")):
            store = self.open(attempt_timeout_s=0.4, deadline_s=0.8)
            with self.assertRaises(BudgetStoreUnavailable):
                store.headroom("t_a", base.TENANT)


if __name__ == "__main__":
    unittest.main()
