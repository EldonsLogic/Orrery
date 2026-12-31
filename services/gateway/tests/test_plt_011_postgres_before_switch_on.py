"""PLT-011 part 5 on PostgreSQL (migration 0009): what holds before a gateway starts the budget housekeeper.

The sweep and the releases this process keeps: which sweeps count against the three, and which do not (a sweep that
wrote some and did not try the rest, a database that is out or takes no writes); the administrator steps refuse a
"who" or "why" that only looks filled in; the settle step's order of tenants; the administrator step's answers by the
state of the hold; the alarm for a charge the store refused; migration 0009 and gateways of version 8 and 9. Without a
server every test is skipped; with REQUIRE_PG_TESTS=1 (CI) that is an error.
"""
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plt_011_pg as pg  # noqa: E402
import test_plt_011_postgres as base  # noqa: E402  (its classes are not imported here, so they do not run twice)
from test_plt_011_budget_store import _regional, _regional_meter, _transport  # noqa: E402
from test_plt_011_postgres_late_release import CONFIG, LAYERS, WRITE_OFF, Case, spent  # noqa: E402
from test_plt_011_postgres_release import due_row, rows  # noqa: E402
from gateway import BudgetStoreUnavailable, Spend  # noqa: E402
from gateway.budget_store import UnsettledCharge, new_op_id  # noqa: E402
from gateway.housekeeper import BudgetHousekeeper, HousekeeperConfig  # noqa: E402

BLANKS = {"empty": "", "spaces": "   ", "tab": "\t", "newline": "\n", "return": "\r\n", "no-break space": "\u00a0",
          "narrow no-break space": "\u202f", "ideographic space": "\u3000", "zero-width space": "\u200b",
          "zero-width joiner": "\u200d", "zero-width non-joiner": "\u200c", "word joiner": "\u2060",
          "byte order mark": "\ufeff", "soft hyphen": "\u00ad", "direction mark": "\u200f",
          "Hangul filler": "\u3164", "braille blank": "\u2800", "control": "\u0001\u001f", "delete": "\u007f",
          "next line": "\u0085", "C1 control": "\u009b", "unassigned ignorable": "\ufff0",
          "shorthand format": "\U0001bca0", "tag": "\U000e0001", "mixed": " \t\u00a0\u200b\n"}


def db() -> pg.Database:
    return base.DB


def setUpModule() -> None:
    base.setUpModule()


def tearDownModule() -> None:
    base.tearDownModule()


class KeptReleaseWaitTests(Case):
    """Which sweeps a kept release holds back, and which of them count against the three."""

    def keep(self, store, ops: list[str], ttl_s: float = 600) -> list:
        holds = [self.sent(store, cost=10, ttl_s=ttl_s) for _ in ops]
        for op, hold in zip(ops, holds):
            store._releases[op] = ("t_a", hold.hold_id)
        return holds

    def writes(self, store, fail: set | None = None, delay_s: float = 0.0, state: str | None = None):
        """record_release takes `delay_s`; for the ids in `fail` it then fails, as a write that timed out (no SQLSTATE)
        or with `state`."""
        real = store._db.call

        def call(op, sql, args, deadline_s):
            if op == "record_release":
                time.sleep(delay_s)
                if fail is not None and args[1] in fail:
                    error = BudgetStoreUnavailable("budget store unavailable")
                    error.sqlstate = state
                    raise error
            return real(op, sql, args, deadline_s)
        return mock.patch.object(store._db, "call", side_effect=call)

    def held_back(self, store) -> None:
        with self.assertLogs("gateway.budget_postgres", logging.WARNING), self.assertRaises(BudgetStoreUnavailable):
            store.sweep()

    def test_a_kept_release_this_sweep_did_not_try_holds_the_charge_back_when_no_write_failed(self) -> None:
        store = self.open(deadline_s=0.8)
        late, *others = [self.sent(store, cost=10, ttl_s=1200) for _ in range(4)]  # reserved first: a reservation writes
        store._releases["op_r"] = ("t_a", late.hold_id)
        with self.writes(store, {"op_r"}):
            for _ in range(3):  # the third goes on and charges nothing: no hold is past its TTL yet
                try:
                    store.sweep()
                except BudgetStoreUnavailable:
                    pass
        store._releases = {**{f"op_s{i}": ("t_a", h.hold_id) for i, h in enumerate(others)}, **store._releases}
        db().advance(1300)
        with self.writes(store, delay_s=0.3):  # healthy and slow: three are written, the last is never tried
            self.held_back(store)
        self.assertEqual((list(store._releases), spent("t_a"), store._held_sweeps), (["op_r"], [0, 0], 0))
        self.assertEqual(store.sweep(), ())  # written down: its hold ends free
        self.assertEqual(rows("SELECT state FROM gateway_budget.hold WHERE hold_id = $1", late.hold_id),
                         [("released",)])
        self.assertEqual(spent("t_a"), [0, 0])

    def test_a_backlog_where_nothing_is_written_goes_on_at_the_third_counted_sweep(self) -> None:
        store = self.open(deadline_s=0.5)
        crash = self.sent(store, cost=7)
        holds = self.keep(store, [f"op_b{i}" for i in range(6)])
        db().advance(700)
        with self.writes(store, {f"op_b{i}" for i in range(6)}, delay_s=0.3):  # two tried per sweep, both time out
            for _ in range(2):
                self.held_back(store)
            self.assertEqual(spent("t_a"), [0, 0])
            with self.assertLogs("gateway.budget_postgres", logging.ERROR) as logs:
                charged = store.sweep()
        self.assertEqual(set(charged), {crash.hold_id} | {h.hold_id for h in holds})
        self.assertIn("goes on with releases still kept in this process: region=r1 kept=6", "\n".join(logs.output))
        self.assertEqual(len(store._releases), 6)  # still kept and retried

    def test_a_sweep_that_wrote_some_and_did_not_try_the_rest_counts_nothing(self) -> None:
        store = self.open(deadline_s=0.8)
        self.keep(store, ["op_f", "op_w1", "op_w2", "op_u"])
        db().advance(700)
        with self.writes(store, {"op_f"}, delay_s=0.3):
            self.held_back(store)
        self.assertEqual(store._held_sweeps, 0)
        self.assertEqual(sorted(store._releases), ["op_f", "op_u"])

    def test_a_count_starts_again_after_a_sweep_went_on(self) -> None:
        store = self.open()
        self.keep(store, ["op_x"])
        with self.writes(store, {"op_x"}):
            for _ in range(2):
                self.held_back(store)
            with self.assertLogs("gateway.budget_postgres", logging.ERROR):
                store.sweep()
            self.held_back(store)  # a new count: the next one holds back again
        self.assertEqual(store._held_sweeps, 1)

    def test_a_release_kept_while_the_sweep_wrote_holds_the_charge_back_and_counts_nothing(self) -> None:
        store = self.open()
        self.keep(store, ["op_new"])
        db().advance(700)
        store._held_sweeps = 2
        with mock.patch.object(store, "_flush_releases", return_value=(set(), [], 0)):  # kept after the writes began
            self.held_back(store)
        self.assertEqual((store._held_sweeps, spent("t_a")), (2, [0, 0]))

    def test_a_sweep_that_keeps_nothing_starts_the_count_again(self) -> None:
        store = self.open()
        self.keep(store, ["op_x"])
        with self.writes(store, {"op_x"}):
            for _ in range(2):
                self.held_back(store)
        self.assertEqual(store.sweep(), ())  # written down: nothing kept
        self.keep(store, ["op_y"])
        with self.writes(store, {"op_y"}):
            for _ in range(2):
                self.held_back(store)  # the count is 1, then 2: never the old 2, then 3
        self.assertEqual(store._held_sweeps, 2)

    @staticmethod
    def refusing(how: str):
        """Makes the database refuse every write of the gateway's login in one way; returns what undoes it."""
        user = db().login()["user"]
        if how == "read only":
            db().admin(f"ALTER ROLE {user} SET default_transaction_read_only = on", database="postgres")
            return lambda: db().admin(f"ALTER ROLE {user} RESET default_transaction_read_only", database="postgres")
        if how == "no right":
            db().admin("REVOKE EXECUTE ON FUNCTION gateway_budget.record_release FROM gateway_budget_runtime")
            return lambda: db().admin("GRANT EXECUTE ON FUNCTION gateway_budget.record_release TO "
                                      "gateway_budget_runtime")
        # full: every new row is refused as a full disk refuses it
        db().admin("CREATE FUNCTION public.plt011_disk_full() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
                   "RAISE EXCEPTION 'disk full' USING ERRCODE = '53100'; END $$; "
                   "CREATE TRIGGER disk_full BEFORE INSERT ON gateway_budget.unsettled "
                   "FOR EACH ROW EXECUTE FUNCTION public.plt011_disk_full()", script=True)
        return lambda: db().admin("DROP TRIGGER disk_full ON gateway_budget.unsettled; "
                                  "DROP FUNCTION public.plt011_disk_full()", script=True)

    def test_a_database_that_takes_no_writes_uses_up_no_wait(self) -> None:
        for how in ("read only", "no right", "full"):
            with self.subTest(how=how):
                db().reset()
                (hold,) = self.keep(self.open(), ["op_k"])
                kept = {"op_k": ("t_a", hold.hold_id)}
                db().advance(700)
                undo = self.refusing(how)
                try:
                    store = self.open(attempt_timeout_s=0.4, deadline_s=0.8)  # new connections see the change
                    store._releases = dict(kept)
                    for _ in range(4):
                        self.held_back(store)
                    self.assertEqual(spent("t_a"), [0, 0])
                    self.assertEqual(store._takes_writes(), how != "read only")
                finally:
                    undo()
                # Writes are back; the same store goes on, on new connections.
                db().admin("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = $1",
                           db().login()["user"], database="postgres")
                with self.writes(store, {"op_k"}):  # one more failure is only the first of three
                    self.held_back(store)
                self.assertEqual(spent("t_a"), [0, 0])
                self.assertEqual(store.sweep(), ())
                self.assertEqual(rows("SELECT state FROM gateway_budget.hold WHERE hold_id = $1", hold.hold_id),
                                 [("released",)])

    def test_a_write_cut_by_our_clock_keeps_the_code_the_server_gave_before(self) -> None:
        store = self.open(attempt_timeout_s=0.3, deadline_s=0.6)
        (hold,) = self.keep(store, ["op_full"])
        db().advance(700)
        real, tries = store._db._once, []

        async def once(sql, args, full):
            if "record_release" not in sql:
                return await real(sql, args, full)
            first = not any(a is args for a in tries)  # every attempt of one call gets the same arguments
            tries.append(args)
            if first:  # a full disk, which is retried
                error = RuntimeError("full")
                error.sqlstate = "53100"
                raise error
            await asyncio.sleep(10)  # the next attempt is cut by our own clock: no code
        with mock.patch.object(store._db, "_once", once):
            with self.assertRaises(BudgetStoreUnavailable) as caught:
                store._write_release("op_x", "t_a", hold.hold_id, 0.6)
            self.assertEqual(caught.exception.sqlstate, "53100")
            self.assertNotIn("full", str(caught.exception))
            for _ in range(4):
                self.held_back(store)
        self.assertEqual((store._held_sweeps, spent("t_a")), (0, [0, 0]))
        self.assertGreater(len(tries), 2 * len({id(a) for a in tries}) - 1)  # each call: the code, then a cut

    def test_the_probe_counts_a_sweep_only_where_the_database_takes_writes(self) -> None:
        store = self.open()
        self.assertTrue(store._takes_writes())
        real = store._db.call
        for answer in ([(False,)], [], [(None,)]):
            with self.subTest(answer=answer), mock.patch.object(
                    store._db, "call", side_effect=lambda op, *a, answer=answer: answer if op == "probe" else real(
                        op, *a)):
                self.assertFalse(store._takes_writes())


class BlankWhoAndWhyTests(Case):
    def test_the_release_step_refuses_every_who_or_why_that_only_looks_filled_in(self) -> None:
        import asyncpg

        store = self.open()
        op = new_op_id()
        due_row(op, "t_a", self.sent(store).hold_id)
        for name, blank in BLANKS.items():
            for who, why in ((blank, "why"), ("ops", blank)):
                with self.subTest(name=name, who=who == blank), self.assertRaisesRegex(
                        asyncpg.RaiseError, "needs who decided and why"):
                    db().admin(WRITE_OFF, "r1", op, who, why)
        self.assertEqual(rows("SELECT release_due FROM gateway_budget.unsettled WHERE charge_id = $1", op), [(True,)])
        self.assertEqual(db().admin(WRITE_OFF, "r1", op, "\u0633\u0627\u0645\u064a", " \u0663 ")[0][0], "released")

    def test_the_charge_step_refuses_them_too(self) -> None:
        import asyncpg

        store = self.open()
        charge = UnsettledCharge(new_op_id(), "t_a", self.sent(store).hold_id, 30, 2, Spend(10, 1))
        store.record_unsettled(charge)
        sql = "SELECT gateway_budget.write_off($1, $2, $3)"
        for name, blank in BLANKS.items():
            for who, why in ((blank, "why"), ("ops", blank)):
                with self.subTest(name=name, who=who == blank), self.assertRaisesRegex(
                        asyncpg.RaiseError, "needs who decided and why"):
                    db().admin(sql, charge.charge_id, who, why)
        self.assertEqual(db().unsettled("charge_due"), 1)
        self.assertTrue(db().admin(sql, charge.charge_id, "ops", "checked by hand")[0][0])


class SettleOrderTests(Case):
    def test_a_tenant_never_tried_comes_before_one_with_a_tried_and_a_new_row(self) -> None:
        store = self.open()
        hb, ha1, ha2 = self.sent(store, "t_b"), self.sent(store), self.sent(store)  # reserved first: a charge latches
        b, a1, a2 = (UnsettledCharge(new_op_id(), t, h.hold_id, 30, 2, Spend(10, 1))
                     for t, h in (("t_b", hb), ("t_a", ha1), ("t_a", ha2)))
        store.record_unsettled(b)  # the oldest, never tried
        store.record_unsettled(a1)
        db().admin("UPDATE gateway_budget.unsettled SET tried_at = now() WHERE charge_id = $1", a1.charge_id)
        store.record_unsettled(a2)  # new, never tried
        self.assertEqual(db().unsettled("charge_due"), 3)
        self.assertEqual(rows("SELECT * FROM gateway_budget.due_tenants('r1', 10)"), [("t_b",), ("t_a",)])
        self.assertEqual(rows("SELECT * FROM gateway_budget.due_tenants('r1', 1)"), [("t_b",)])
        self.assertEqual(store.settle_all(1), ())
        self.assertEqual(db().unsettled(f"charge_due AND charge_id = '{b.charge_id}'"), 0)  # replayed first
        self.assertEqual(db().unsettled("charge_due"), 2)


class WriteOffAnswerTests(Case):
    """The release step's answer by the state of the hold, and what may stop it."""

    def test_a_hold_released_by_another_operation_answers_ended(self) -> None:
        store = self.open()
        hold = self.sent(store)
        self.assertTrue(store.release(hold.hold_id, tenant_id="t_a"))
        op = new_op_id()
        due_row(op, "t_a", hold.hold_id)
        self.assertEqual(db().admin(WRITE_OFF, "r1", op, "ops", "why")[0][0], "ended")

    def test_an_unsent_hold_past_its_ttl_answers_ended_and_keeps_no_trace(self) -> None:
        store = self.open()
        hold = self.hold(store, layers=LAYERS["t_a"])
        db().advance(700)
        self.assertIn(hold.hold_id, store.sweep())  # ended free, never charged
        op = new_op_id()
        due_row(op, "t_a", hold.hold_id)
        self.assertEqual(db().admin(WRITE_OFF, "r1", op, "ops", "why")[0][0], "ended")
        self.assertEqual(rows("SELECT charged_at FROM gateway_budget.unsettled WHERE charge_id = $1", op), [(None,)])
        self.assertEqual(spent("t_a"), [0, 0])

    def test_any_row_of_the_holds_call_stops_it_and_another_tenants_rows_never_do(self) -> None:
        import asyncpg

        insert = ("INSERT INTO gateway_budget.unsettled (charge_id, tenant_id, hold_id, cost, tokens, est_cost, "
                  "est_tokens, late, charge_due, event_due) VALUES ($1, $2, $3, 1, 1, 1, 1, false, false, $4)")
        store = self.open()
        event_only, finished, other = [self.sent(store) for _ in range(3)]  # reserved first: a row latches t_a
        for left, hold in (("event only", event_only), ("finished", finished)):
            with self.subTest(left=left):
                op = new_op_id()
                due_row(op, "t_a", hold.hold_id)
                db().admin(insert, new_op_id(), "t_a", hold.hold_id, left == "event only")
                with self.assertRaises(asyncpg.ObjectNotInPrerequisiteStateError):
                    db().admin(WRITE_OFF, "r1", op, "ops", "why")
        op = new_op_id()
        due_row(op, "t_a", other.hold_id)
        db().admin(insert, new_op_id(), "t_b", other.hold_id, False)
        db().admin("INSERT INTO gateway_budget.owed (owed_id, kind, tenant_id, over_cost, over_tokens, late) "
                   "VALUES ($1, 'overrun', 't_b', 1, 0, false)", other.hold_id)
        self.assertEqual(db().admin(WRITE_OFF, "r1", op, "ops", "why")[0][0], "released")

    def test_the_index_of_the_alarm_read_covers_every_row_still_due(self) -> None:
        self.assertEqual(rows("SELECT pg_get_indexdef('gateway_budget.unsettled_due_age'::regclass)"), [(
            "CREATE INDEX unsettled_due_age ON gateway_budget.unsettled USING btree (recorded_at) "
            "WHERE (charge_due OR event_due)",)])


class RefusedChargeTests(Case):
    def test_a_charge_refused_for_its_content_raises_the_alarm_by_ids_while_the_store_is_out(self) -> None:
        store = self.open()
        hold = self.sent(store)
        charge = UnsettledCharge(new_op_id(), "t_a", hold.hold_id, 30, 2, Spend(10, 1), event={"x": object()})
        store.record_unsettled(charge)
        count, first = store.refused_charges()
        self.assertEqual((count, first.item_id, first.kind, first.tenant_id), (1, charge.charge_id, "refused", "t_a"))
        keeper = BudgetHousekeeper(_regional(_regional_meter([]), store, _transport(1, 1)), HousekeeperConfig(**CONFIG))
        self.addCleanup(keeper.stop, 5)
        with mock.patch.object(store._db, "call", side_effect=BudgetStoreUnavailable("budget store unavailable")), \
                self.assertLogs("gateway", logging.WARNING) as logs:
            self.assertIn("backlog", keeper.run_once("r1"))
        line = [r.getMessage() for r in logs.records if "refused by the store" in r.getMessage()]
        self.assertEqual(len(line), 1)
        self.assertTrue(line[0].startswith(f"budget housekeeping alarm: charge refused by the store: region=r1 "
                                           f"charge={charge.charge_id} tenant=t_a age_s="), line)
        self.assertTrue(line[0].endswith(" refused=1"))
        self.assertEqual(self.open().refused_charges(), (0, None))


class MigrationTests(Case):
    def test_migration_0009_runs_on_version_8_only_and_again_after_a_break(self) -> None:
        import asyncpg

        name = f"plt011_m9v_{os.getpid()}"
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        texts = [m.read_text(encoding="utf-8") for m in pg.MIGRATIONS[:9]]
        for text in texts[:7]:
            db().admin(text, database=name, script=True)
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 8"):
            db().admin(texts[8], database=name, script=True)
        db().admin(texts[7], database=name, script=True)
        state = ("SELECT (SELECT version FROM gateway_budget.schema_version), "
                 "to_regprocedure('gateway_budget.looks_blank(text)') IS NOT NULL")

        async def broken() -> None:  # the whole file but its COMMIT, then the connection is lost
            conn = await db().connect(name)
            try:
                await conn.execute(texts[8].replace("COMMIT;", ""))
            finally:
                conn.terminate()
        asyncio.run(broken())
        self.assertEqual(tuple(db().admin(state, database=name)[0]), (8, False))
        db().admin(texts[8], database=name, script=True)
        self.assertEqual(tuple(db().admin(state, database=name)[0]), (9, True))
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 8"):
            db().admin(texts[8], database=name, script=True)

    def test_the_changed_functions_pin_their_search_path_and_keep_their_rights(self) -> None:
        functions = rows("SELECT p.proname, p.prosecdef, p.proconfig, "
                         "has_function_privilege('gateway_budget_runtime', p.oid, 'EXECUTE'), "
                         "EXISTS (SELECT FROM aclexplode(p.proacl) a WHERE a.grantee = 0) FROM pg_proc p "
                         "WHERE p.pronamespace = 'gateway_budget'::regnamespace AND p.proname IN "
                         "('looks_blank', 'write_off', 'write_off_release', 'due_tenants') ORDER BY 1")
        path = ["search_path=pg_catalog, gateway_budget, pg_temp"]
        self.assertEqual(functions, [
            ("due_tenants", True, path, True, False), ("looks_blank", False, ["search_path=pg_catalog, pg_temp"],
                                                       False, False),
            ("write_off", False, path, False, False), ("write_off_release", False, path, False, False)])

    def test_a_version_9_gateway_on_a_version_8_database_serves_calls_and_every_step(self) -> None:
        login = _database(self, 8)
        store = self.open(connect_args=lambda: login)
        hold = self.hold(store, layers=LAYERS["t_a"])
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=5, tokens=1, op_id=new_op_id())
        keeper = BudgetHousekeeper(_regional(_regional_meter([]), store, _transport(1, 1)),
                                   HousekeeperConfig(**CONFIG))
        self.addCleanup(keeper.stop, 5)
        self.assertEqual(keeper.run_once("r1"), ())


def _database(case: Case, migrations: int) -> dict:
    name = f"plt011_m9_{migrations}_{os.getpid()}"
    user, password = f"{name}_gw", os.urandom(8).hex()
    case.addCleanup(db().admin, f"DROP ROLE IF EXISTS {user}", database="postgres")
    db().admin(f"CREATE DATABASE {name}", database="postgres")
    case.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
    for migration in pg.MIGRATIONS[:migrations]:
        db().admin(migration.read_text(encoding="utf-8"), database=name, script=True)
    db().admin("INSERT INTO gateway_budget.store_region (region) VALUES ('r1')", database=name)
    db().admin(f"CREATE ROLE {user} LOGIN PASSWORD '{password}' IN ROLE gateway_budget_runtime", database=name)
    db().admin(f"GRANT CONNECT ON DATABASE {name} TO {user}", database=name)
    return {**db().login(), "database": name, "user": user, "password": password}


if __name__ == "__main__":
    unittest.main()
