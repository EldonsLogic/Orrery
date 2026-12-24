"""PLT-011 slice C1 on PostgreSQL: owed usage events and alerts with real gateway processes, some killed with SIGKILL.

Crash points (README, "Owed events and alerts"): killed after its commit landed and before it sent anything; after it
claimed and before it sent; after it sent and before it acknowledged (sent again, same event id: at least once); a
commit whose answer was lost; a settling process gone after its replay; two deliverers at once. Without a server every
test is skipped; with REQUIRE_PG_TESTS=1 (CI) that is an error. How to run: services/gateway/README.md.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plt_011_pg as pg  # noqa: E402
import test_plt_011_postgres as base  # noqa: E402  (its classes are not imported here, so they do not run twice)
from test_plt_011_postgres import WHO  # noqa: E402
from gateway import HoldNotFound, Spend  # noqa: E402
from gateway.budget_store import UnsettledCharge, new_op_id  # noqa: E402
from gateway import budget_postgres  # noqa: E402

A = [("tenant", "t_a", 100)]


def setUpModule() -> None:
    base.setUpModule()


def tearDownModule() -> None:
    base.tearDownModule()


def db() -> pg.Database:
    return base.DB


def end_claims() -> None:
    db().admin("UPDATE gateway_budget.owed SET leased_until = leased_until - interval '3601 seconds'")


def owed_keys() -> list:
    return sorted(tuple(r) for r in db().admin("SELECT owed_id, kind FROM gateway_budget.owed"))


class OwedProcessTests(base.PgCase):
    start, go, kill = base.ProcessTests.start, base.ProcessTests.go, base.ProcessTests.kill

    def deliverer(self, ack: bool = True, **kw):
        (w,) = self.start([dict(job="deliver", layers=A, ack=ack, **kw)])
        self.go(w)
        self.assertEqual(w.stdout.readline().strip(), "claimed")
        return w

    def sent(self, w) -> list:
        self.go(w)
        return json.loads(w.stdout.readline())

    def acked(self, w) -> str:
        self.go(w)
        return w.stdout.readline().strip()

    def committed_by_a_killed_process(self) -> str:
        (w,) = self.start([dict(job="commit_owing", layers=A, event_id="e_k1")])
        self.go(w)
        hold_id = w.stdout.readline().strip()
        self.kill(w)  # the commit landed; nothing was sent or acknowledged
        return hold_id

    def test_a_process_killed_after_its_commit_leaves_the_event_and_alert_to_another_once(self) -> None:
        hold_id = self.committed_by_a_killed_process()
        self.assertEqual(owed_keys(), [(hold_id, "event"), (hold_id, "overrun")])
        self.assertEqual(self.sent(self.deliverer()), [])  # held by the dead process until its claim ends
        end_claims()
        w = self.deliverer()
        self.assertEqual(self.sent(w), [[hold_id, "event", "e_k1"], [hold_id, "overrun", None]])
        self.assertEqual(self.acked(w), "2")
        self.assertEqual(owed_keys(), [])
        self.assertEqual(db().totals("tenant", "t_a", "t_a")[0], [15, 1])  # charged once

    def test_a_deliverer_killed_after_its_claim_is_replaced_once_its_claim_ends(self) -> None:
        hold_id = self.committed_by_a_killed_process()
        end_claims()
        self.kill(self.deliverer())  # claimed, nothing sent
        self.assertEqual(self.sent(self.deliverer()), [])
        end_claims()
        w = self.deliverer()
        self.assertEqual([k[:2] for k in self.sent(w)], [[hold_id, "event"], [hold_id, "overrun"]])
        self.assertEqual(self.acked(w), "2")
        self.assertEqual(db().admin("SELECT count(*) FROM gateway_budget.owed")[0][0], 0)

    def test_a_deliverer_killed_after_sending_and_before_its_ack_sends_again_with_the_same_event_id(self) -> None:
        # At least once, as the README says: the receiver drops the repeat by event id (an alert: hold id and kind).
        self.committed_by_a_killed_process()
        end_claims()
        first = self.deliverer(ack=False)
        once = self.sent(first)
        self.kill(first)
        end_claims()
        w = self.deliverer()
        self.assertEqual(self.sent(w), once)
        self.assertEqual((self.acked(w), owed_keys()), ("2", []))

    def test_two_deliverers_at_once_never_take_the_same_item(self) -> None:
        store = self.open()
        for _ in range(60):
            store.record_unsettled(UnsettledCharge(new_op_id(), "t_a", None, 1, 1, layers=base.TENANT,
                                                   charge_due=False, event_due=True,
                                                   event={"event_id": new_op_id(), "tenant_id": "t_a"}))
        keys = owed_keys()
        with pg.LayerLock(db(), "", f"SELECT FROM gateway_budget.owed WHERE owed_id = '{keys[0][0]}' FOR UPDATE"):
            workers = self.start([dict(job="deliver", layers=A, limit=40)] * 2)
            for w in workers:
                self.go(w)
            for w in workers:
                self.assertEqual(w.stdout.readline().strip(), "claimed")  # the locked row is skipped, not waited for
            got = [self.sent(w) for w in workers]
        self.assertTrue(all(len(g) <= 40 for g in got))  # however the two interleave
        self.assertEqual(sorted(tuple(k[:2]) for g in got for k in g), [k for k in keys if k != keys[0]])
        self.assertEqual([self.acked(w) for w in workers], [str(len(g)) for g in got])
        self.assertEqual(owed_keys(), [keys[0]])

    def test_a_replay_by_a_process_that_then_dies_owes_its_alert_once(self) -> None:
        store = self.open()
        hold = self.hold(store, cost=40)
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        store.record_unsettled(UnsettledCharge(new_op_id(), "t_a", hold.hold_id, 50, 1, Spend(40, 1), attribution=WHO))
        (w,) = self.start([dict(job="settle", layers=A)])
        self.go(w)
        self.assertEqual(w.stdout.readline().strip(), "0")
        self.kill(w)
        (item,) = store.claim_owed("t_a", claim="c_1")
        self.assertEqual((item.kind, item.alert.overrun_cost_micro_usd, item.alert.hold_id),
                         ("overrun", 10, hold.hold_id))
        self.assertEqual(self.sent(self.deliverer()), [])  # claimed: nobody else sends it

    def test_a_commit_whose_answer_was_lost_owes_once(self) -> None:
        proxy = pg.Proxy(db())
        self.addCleanup(proxy.close)
        store = self.open(port=proxy.port)
        hold = self.hold(store, cost=40)
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        proxy.fault = "after"  # committed, answer lost: the store asks again with the same operation id
        outcome = store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=50, tokens=1,
                               event={"event_id": "e_1", "tenant_id": "t_a"}, owed_by="c_1")
        self.assertEqual((proxy.fired, outcome.overrun_cost_micro_usd), (1, 10))
        self.assertEqual(owed_keys(), [(hold.hold_id, "event"), (hold.hold_id, "overrun")])
        self.assertEqual(store.ack_owed("t_a", "c_1", tuple(owed_keys())), 2)
        with self.assertRaises(HoldNotFound):  # a second commit under another operation id owes nothing
            store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=50, tokens=1, owed_by="c_2")
        self.assertEqual(owed_keys(), [])


class OwedSqlTests(base.PgCase):
    def test_migration_0004_runs_once_on_version_3_only(self) -> None:
        import asyncpg

        name = f"plt011_m4_{os.getpid()}"
        db().admin(f"CREATE DATABASE {name}", database="postgres")
        self.addCleanup(db().admin, f"DROP DATABASE {name} WITH (FORCE)", database="postgres")
        texts = [m.read_text(encoding="utf-8") for m in pg.MIGRATIONS[:4]]
        db().admin(texts[0], database=name, script=True)
        db().admin(texts[1], database=name, script=True)
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 3"):
            db().admin(texts[3], database=name, script=True)
        db().admin(texts[2], database=name, script=True)
        db().admin(texts[3], database=name, script=True)
        self.assertEqual(db().admin("SELECT version FROM gateway_budget.schema_version", database=name)[0][0], 4)
        with self.assertRaisesRegex(asyncpg.RaiseError, "not at version 3"):
            db().admin(texts[3], database=name, script=True)

    def test_the_readme_query_lists_what_is_owed(self) -> None:
        store = self.open()
        hold = self.hold(store, cost=40)
        store.mark_sent(hold.hold_id, tenant_id="t_a")
        store.commit(hold.hold_id, tenant_id="t_a", cost_micro_usd=50, tokens=1, owed_by="c_1")
        rows = db().admin("SELECT tenant_id, owed_id, kind, owed_at, tries, leased_until FROM gateway_budget.owed "
                          "ORDER BY owed_at")
        self.assertEqual([(r["tenant_id"], r["owed_id"], r["kind"]) for r in rows], [("t_a", hold.hold_id, "overrun")])

    def test_an_integrity_or_encoding_refusal_is_not_an_outage_and_logs_its_code(self) -> None:
        # N3 of #971 (B03, B22) and N1: refused at once, never retried, logged with the driver's type and code only.
        # asyncpg reports a value it cannot encode as DataError/22000; a ValueError with no code is a driver fault.
        class Broken:
            async def fetch(self, *args):
                raise ValueError("not a number")

            def terminate(self) -> None:
                pass

        store = self.open()
        store.headroom("t_a", base.TENANT)
        for sql, args, code in (("DO $$ BEGIN RAISE EXCEPTION 'x' USING ERRCODE = '23505'; END $$", (), "/23505"),
                                ("SELECT $1::int", ("not a number",), "DataError/22000"),
                                ("SELECT 1", (), "ValueError/None")):
            if code.startswith("ValueError"):
                store._db._idle.append(Broken())
            with self.subTest(code=code), self.assertLogs("gateway.budget_postgres", "WARNING") as logs:
                with self.assertRaises(budget_postgres._Refused):
                    store._db.call("probe", sql, args, 5.0)
            (line,) = logs.output
            self.assertIn("op=probe error=", line)
            self.assertIn(code, line)
            self.assertNotIn("_Refused", line)
            self.assertNotIn("not a number", line)
        self.assertIsNotNone(store.headroom("t_a", base.TENANT))  # the store still answers


if __name__ == "__main__":
    unittest.main()
