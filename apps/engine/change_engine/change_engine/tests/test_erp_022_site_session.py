"""ERP-022, ADR-0157: a call for one tenant never runs in another tenant's site database.

The shared simulator cannot show this: its `init` always rebinds and its database follows the current site live. The
fake below follows the pinned engine instead (frappe 15.131.0, `frappe/__init__.py`, read in the dev image
frappe/erpnext:v15.129.2 on 2026-12-25): `init` returns at once when already initialised (:202), sets the site before it
raises for a missing one (:229, :354), `connect(site)` only calls `init` (:282-283) and binds the database named by the
initialised site's config; the connection opens at the first query (`database/database.py:221`); `destroy()` closes the
connection, then releases the binding (:434). Every statement is logged with the database it ran on. Synthetic data only.
"""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from change_engine.adapter.frappe_backend import FrappeBackendError, FrappeRuntimeBackend, FrappeSiteResolver

TA, TB = "t_alpha", "t_beta"
SITE_A, SITE_B = "a.localhost", "b.localhost"


class _IncorrectSitePath(Exception):
    pass


class _Local:
    def __release_local__(self) -> None:
        self.__dict__.clear()


class _DB:
    def __init__(self, engine: "EngineLike", database: str) -> None:
        self.engine, self.database, self.open, self.closed, self.pending = engine, database, False, False, []

    def sql(self, query: str, params: tuple = (), as_dict: bool = False):
        eng = self.engine
        if not self.open:
            if self.database in eng.lost:
                raise RuntimeError("Lost connection to the database server")
            self.open = True
        q = " ".join(query.split())
        eng.log.append((self.database, q, tuple(params or ())))
        rows = eng.databases[self.database]
        if q == "SELECT DATABASE()":
            return ((eng.reported.get(self.database, self.database),),)
        if q.startswith(("CREATE TABLE", "ALTER TABLE")):
            return ()
        if "information_schema" in q:
            return ((1,),)
        if q.startswith("INSERT INTO"):
            if params[0] in rows and "ON DUPLICATE KEY UPDATE" not in q:
                raise RuntimeError("Duplicate entry")
            rows[params[0]] = {"tenant_id": params[0], "state": params[1], "site_class": params[2],
                               "engine_target_json": params[3], "blueprint_id": params[4], "country_pack": params[5],
                               "applied_json": params[6], "applied_ids_json": params[7], "history_json": params[8],
                               "sync_version": params[9], "config_json": params[10], "retained_json": params[11],
                               "write_token": params[12]}
            return ()
        if "WHERE tenant_id = %s" in q:
            row = rows.get(params[0])
            return [dict(row) if as_dict else tuple(row.values())] if row else []
        raise AssertionError(f"unexpected statement: {q}")

    def commit(self) -> None:
        pass

    def close(self) -> None:
        if self.engine.close_fails:
            raise RuntimeError("close failed")
        self.closed = True


class EngineLike:
    IncorrectSitePath = _IncorrectSitePath

    def __init__(self, **sites: str) -> None:
        self.sites = {SITE_A: "db_a", **sites}
        self.databases: dict[str, dict] = {db: {} for db in ("db_a", "db_b")}
        self.local, self.log, self.lost, self.refused, self.reported, self.close_fails = _Local(), [], set(), set(), {}, False

    @property
    def db(self):
        return getattr(self.local, "db", None)

    def init(self, site: str, sites_path: str = ".", new_site: bool = False, force: bool = False) -> None:
        if getattr(self.local, "initialised", None) and not force:
            return
        self.local.site = site
        if site not in self.sites:
            raise _IncorrectSitePath(f"{site} does not exist")
        self.local.conf = SimpleNamespace(db_name=self.sites[site])
        self.local.initialised = True

    def connect(self, site: str | None = None) -> None:
        if site:
            self.init(site)
        if self.local.conf.db_name in self.refused:  # a refused login fails in connect, before any query
            raise RuntimeError("Access denied")
        self.local.db = _DB(self, self.local.conf.db_name)

    def destroy(self) -> None:
        if self.db:
            self.db.close()
        self.local.__release_local__()


def _state(blueprint: str) -> dict:
    return {"state": "ready", "site_class": "sandbox", "engine_target": {"adapter": "x"}, "blueprint_id": blueprint,
            "country_pack": "sa", "applied": None, "applied_ids": set(), "history": [], "sync_version": 0,
            "config": {}, "retained": {}, "write_token": None}


class TestSiteSession(unittest.TestCase):
    def setUp(self) -> None:
        self.eng = EngineLike()
        self.backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={TA: SITE_A, TB: SITE_B}),
                                            frappe_factory=lambda: self.eng)
        self.backend.persist_site_state(TA, _state("bp-a"))

    def _make_b(self, with_row: bool = True) -> None:
        self.eng.sites[SITE_B] = "db_b"
        if with_row:
            self.backend.persist_site_state(TB, _state("bp-b"))

    def _refused(self, fn, *args):
        with self.assertRaises(FrappeBackendError) as raised:
            fn(*args)
        self.assertEqual((raised.exception.code, raised.exception.side_effect_free), ("engine_unavailable", True))
        return raised.exception

    def assert_tenant_stayed_home(self) -> None:
        home = {TA: "db_a", TB: "db_b"}
        for database, query, params in self.eng.log:
            for tenant in (TA, TB):
                if tenant in params:
                    self.assertEqual(database, home[tenant], f"{tenant} ran in {database}: {query}")

    def assert_unbound(self) -> None:
        self.assertIsNone(getattr(self.eng.local, "initialised", None))

    # The review's four traces (#1047 round 1, H1)
    def test_trace1_missing_site_then_other_site_then_created_site_reads_its_own_row(self) -> None:
        self.assertIsNone(self.backend.load_site_state(TB))
        self.assertIsNone(self.backend.load_site_state(TB), "a missing site stays 'new', not refused")
        self.assertEqual(self.backend.load_site_state(TA)["blueprint_id"], "bp-a")
        self._make_b()
        self.assertEqual(self.backend.load_site_state(TB)["blueprint_id"], "bp-b", "healed in the same process")
        self.assert_tenant_stayed_home()
        self.assert_unbound()

    def test_trace2_write_for_b_after_a_lands_in_b(self) -> None:
        self.assertIsNone(self.backend.load_site_state(TB))  # B does not exist yet: init fails half-way
        self.backend.load_site_state(TA)
        self._make_b(with_row=False)
        self.backend.persist_site_state(TB, _state("bp-b"))
        self.assertNotIn(TB, self.eng.databases["db_a"])
        self.assertEqual(self.eng.databases["db_b"][TB]["blueprint_id"], "bp-b")
        self.assert_tenant_stayed_home()

    def test_trace3_failed_connect_to_b_then_a_reads_and_writes_a(self) -> None:
        self._make_b()
        self.eng.refused.add("db_b")
        err = self._refused(self.backend.load_site_state, TB)
        self.assertFalse(getattr(err, "site_missing", False))
        self.assert_unbound()
        self.eng.refused.clear()
        self.assertEqual(self.backend.load_site_state(TA)["blueprint_id"], "bp-a")
        self.backend.persist_site_state(TA, _state("bp-a2"))
        self.assertEqual(self.eng.databases["db_a"][TA]["blueprint_id"], "bp-a2")
        self.assertEqual(self.eng.databases["db_b"][TB]["blueprint_id"], "bp-b")
        self.assert_tenant_stayed_home()

    def test_trace4_process_bound_to_a_refuses_b_and_keeps_a_open(self) -> None:
        self._make_b()
        self.eng.init(SITE_A)
        self.eng.connect()
        self.eng.db.sql("SELECT DATABASE()")
        self.eng.db.pending.append("caller's uncommitted write")
        before = len(self.eng.log)
        self._refused(self.backend.load_site_state, TB)
        self._refused(self.backend.persist_site_state, TB, _state("bp-wrong"))
        self.assertEqual(len(self.eng.log), before, "nothing ran in A's database")
        self.assertEqual(self.eng.local.site, SITE_A)
        self.assertFalse(self.eng.db.closed)
        self.assertEqual(self.eng.db.pending, ["caller's uncommitted write"])
        self.assertEqual(self.eng.databases["db_b"][TB]["blueprint_id"], "bp-b")

    # The decided behaviour around the traces
    def test_a_lost_connection_is_refused_before_the_call_runs(self) -> None:
        self._make_b()
        self.eng.lost.add("db_b")  # the engine connects at the first query
        calls = []
        with self.assertRaises(FrappeBackendError) as raised:
            with self.backend._site_session(TB) as (f, _):
                calls.append(f)
        self.assertEqual((raised.exception.code, raised.exception.stage, raised.exception.side_effect_free),
                         ("engine_unavailable", "acquire", True))
        self.assertEqual(calls, [], "the call never started")
        self.assert_unbound()

    def test_a_process_bound_to_the_same_site_is_reused_and_left_bound(self) -> None:
        self.eng.init(SITE_A)
        self.eng.connect()
        db = self.eng.db
        self.assertEqual(self.backend.load_site_state(TA)["blueprint_id"], "bp-a")
        self.assertIs(self.eng.db, db)
        self.assertFalse(db.closed)

    def test_sessions_for_a_then_b_in_one_unbound_process_work(self) -> None:
        self._make_b()
        for _ in range(2):
            self.assertEqual(self.backend.load_site_state(TA)["blueprint_id"], "bp-a")
            self.assertEqual(self.backend.load_site_state(TB)["blueprint_id"], "bp-b")
        self.assert_tenant_stayed_home()
        self.assert_unbound()

    def test_connected_database_other_than_the_sites_is_refused(self) -> None:
        self.eng.reported["db_a"] = "db_b"
        self._refused(self.backend.load_site_state, TA)
        self._refused(self.backend.persist_site_state, TA, _state("bp-wrong"))
        self.assertEqual(self.eng.databases["db_a"][TA]["blueprint_id"], "bp-a")
        self.assert_unbound()

    def test_a_failed_close_still_unbinds(self) -> None:
        self._make_b()
        self.eng.close_fails = True
        self.backend.load_site_state(TA)
        self.assert_unbound()
        self.assertEqual(self.backend.load_site_state(TB)["blueprint_id"], "bp-b")
        self.assert_tenant_stayed_home()

    def test_a_binding_that_cannot_be_released_refuses_other_sites(self) -> None:
        self._make_b()
        self.eng.close_fails = True
        with mock.patch.object(_Local, "__release_local__", side_effect=RuntimeError("cannot release")):
            self.backend.load_site_state(TA)
        self._refused(self.backend.load_site_state, TB)
        self.assert_tenant_stayed_home()

    # L1: provisioning never writes over a state copy that exists
    def test_insert_only_write_refuses_an_existing_copy(self) -> None:
        with self.assertRaises(FrappeBackendError) as raised:
            self.backend.persist_site_state(TA, _state("bp-new"), insert_only=True)
        self.assertEqual((raised.exception.code, raised.exception.side_effect_free), ("engine_unavailable", False))
        self.assertEqual(self.eng.databases["db_a"][TA]["blueprint_id"], "bp-a")
        self._make_b(with_row=False)
        self.assertTrue(self.backend.persist_site_state(TB, _state("bp-b"), insert_only=True))

    # L2: an error before the session's own handling (here the site resolver) is a refusal, not "no state"
    def test_an_error_before_the_session_is_a_refusal(self) -> None:
        with mock.patch.object(self.backend.site_resolver, "resolve", side_effect=RuntimeError("resolver down")):
            self._refused(self.backend.load_site_state, TA)


if __name__ == "__main__":
    unittest.main()
