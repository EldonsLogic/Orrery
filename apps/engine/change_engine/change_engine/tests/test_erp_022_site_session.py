"""ERP-022, ADR-0157: a call for one tenant never runs in another tenant's site database.

The shared simulator cannot show this: its `init` always rebinds and its database follows the current site live. The
fake below follows the pinned engine instead (frappe 15.131.0, `frappe/__init__.py`, read in the dev image
frappe/erpnext:v15.129.2 on 2026-12-25): `init` returns at once when already initialised (:202), sets the site before it
raises for a missing one (:229, :354), `connect(site)` only calls `init` (:282-283) and binds the database named by the
initialised site's config; the connection opens at the first query (`database/database.py:221`); `destroy()` closes the
connection, then releases the binding (:434). Every statement is logged with the database it ran on. Synthetic data only.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from typing import Optional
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
        if q.startswith(("SELECT GET_LOCK", "SELECT RELEASE_LOCK", "SELECT 1")) and "tenant_id" not in q:
            return ((1,),)
        if "WHERE tenant_id <> %s" in q:
            return [(1,)] if any(t != params[0] for t in rows) else []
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
        self.init_fails = False

    @property
    def db(self):
        return getattr(self.local, "db", None)

    def init(self, site: str, sites_path: str = ".", new_site: bool = False, force: bool = False) -> None:
        if getattr(self.local, "initialised", None) and not force:
            return
        self.local.site = site
        if site not in self.sites or self.init_fails:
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
        self.sites_dir = tempfile.mkdtemp(prefix="erp022-sites-")
        self.addCleanup(shutil.rmtree, self.sites_dir, True)
        self._marker(self.sites_dir)  # every real sites folder has it before the first site (#1052 r1 M1)
        self._site_file(SITE_A, {"db_name": "db_a", "db_password": "dummy-s3cret-a"})
        self.backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={TA: SITE_A, TB: SITE_B}),
                                            frappe_factory=lambda: self.eng, sites_path=self.sites_dir)
        self.backend.persist_site_state(TA, _state("bp-a"))

    @staticmethod
    def _marker(folder: str) -> None:
        """The engine container's entrypoint writes the sites folder's common_site_config.json before anything else."""
        with open(os.path.join(folder, "common_site_config.json"), "w", encoding="utf-8") as fh:
            json.dump({"redis_cache": "redis://:dummy-s3cret-r@redis-cache:6379"}, fh)

    def _site_file(self, site: str, config, raw: str | None = None) -> None:
        """The site's own site_config.json, the source of the expected database (#1052 M1)."""
        os.makedirs(os.path.join(self.sites_dir, site), exist_ok=True)
        with open(os.path.join(self.sites_dir, site, "site_config.json"), "w", encoding="utf-8") as fh:
            fh.write(raw if raw is not None else json.dumps(config))

    def _make_b(self, with_row: bool = True) -> None:
        self.eng.sites[SITE_B] = "db_b"
        self._site_file(SITE_B, {"db_name": "db_b", "db_password": "dummy-s3cret-b"})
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

    # #1052 M1: the expected database comes from the asked site's own file, never from the binding being checked
    def _bound_to_a_then_failed_forced_init_of_b(self) -> None:
        self.eng.init(SITE_A)
        self.eng.connect()
        self.eng.init_fails = True
        with self.assertRaises(_IncorrectSitePath):
            self.eng.init(SITE_B, force=True)  # the engine sets the new site, then raises: A's config and connection stay
        self.eng.init_fails = False
        self.assertEqual((self.eng.local.site, self.eng.local.conf.db_name), (SITE_B, "db_a"))

    def test_a_failed_forced_init_leaves_b_with_as_connection_and_is_refused(self) -> None:
        self._make_b(with_row=False)
        self._bound_to_a_then_failed_forced_init_of_b()
        db = self.eng.db
        self._refused(self.backend.persist_site_state, TB, _state("bp-wrong"))
        self._refused(self.backend.load_site_state, TB)
        self.assertNotIn(TB, self.eng.databases["db_a"])
        self.assertEqual(self.eng.databases["db_b"], {})
        self.assertTrue(self.eng.local.initialised, "another caller's binding is never unbound")
        self.assertIs(self.eng.db, db)
        self.assertFalse(db.closed)

    def test_a_failed_forced_init_of_a_site_with_no_file_is_refused_not_new(self) -> None:
        self._bound_to_a_then_failed_forced_init_of_b()
        err = self._refused(self.backend.load_site_state, TB)
        self.assertFalse(getattr(err, "site_missing", False))
        self._refused(self.backend.persist_site_state, TB, _state("bp-wrong"))
        self.assertNotIn(TB, self.eng.databases["db_a"])

    def test_a_site_file_that_cannot_give_the_database_is_a_refusal_with_no_secret(self) -> None:
        self._make_b()
        for raw in ('{"db_name": "db_b", "db_password": "dummy-s3cret-b"', '["db_b"]', '{"db_name": ""}', "{}", ""):
            with self.subTest(raw=raw):
                self._site_file(SITE_B, None, raw=raw)
                before = len(self.eng.log)
                err = self._refused(self.backend.load_site_state, TB)
                self._refused(self.backend.persist_site_state, TB, _state("bp-wrong"))
                self.assertEqual(self.eng.databases["db_b"][TB]["blueprint_id"], "bp-b")
                self.assertFalse(any(q.startswith(("SELECT *", "INSERT")) for _, q, _ in self.eng.log[before:]))
                chain, seen = [], err
                while seen is not None:
                    chain.append(repr(seen) + str(seen) + repr(vars(seen)))
                    seen = seen.__cause__ or seen.__context__
                self.assertNotIn("s3cret", " ".join(chain))
                self.assert_unbound()

    def test_a_site_name_outside_the_sites_folder_gives_no_database(self) -> None:
        os.makedirs(os.path.join(self.sites_dir, "inner"), exist_ok=True)
        self._site_file(os.path.join("inner", "x"), {"db_name": "db_x"})
        for name in ("", ".", "..", "../" + os.path.basename(self.sites_dir) + "/" + SITE_A, "inner/x", "a\0b"):
            with self.subTest(name=name):
                self.assertIsNone(self.backend._site_db_name(self.sites_dir, name))
        self.assertEqual(self.backend._site_db_name(self.sites_dir, SITE_A), "db_a")

    def test_no_name_anywhere_is_refused_by_the_none_guard(self) -> None:
        self.eng.init(SITE_A)
        self.eng.connect()  # a caller's binding is reused, so only the checks decide
        self.eng.local.conf.db_name = None
        self.eng.reported["db_a"] = None  # the connection reports no database either
        self._site_file(SITE_A, {})
        self._refused(self.backend.load_site_state, TA)  # three names agree only as "none": refused
        self._site_file(SITE_A, {"db_name": ""})
        self.assertIsNone(self.backend._site_db_name(self.sites_dir, SITE_A), "an empty name is no name")

    def test_the_site_file_and_the_bound_config_must_agree(self) -> None:
        self._site_file(SITE_A, {"db_name": "db_b"})  # file B-named, config and connection A: refused
        self._refused(self.backend.load_site_state, TA)
        self.assert_unbound()

    def test_a_bound_config_other_than_the_site_file_is_refused(self) -> None:
        self.eng.init(SITE_A)
        self.eng.connect()  # file and connection say db_a
        self.eng.local.conf.db_name = "db_b"  # the bound config does not
        self._refused(self.backend.load_site_state, TA)
        self.assertTrue(self.eng.local.initialised)

    # #1052 L-h: the three lines no test pinned
    def test_a_half_bound_process_is_cleared_before_init(self) -> None:
        stale = self.eng.local.db = _DB(self.eng, "db_a")  # a connection left by a failed init, no `initialised`
        self.assertEqual(self.backend.load_site_state(TA)["blueprint_id"], "bp-a")
        self.assertTrue(stale.closed, "the stale connection is closed before this session binds")

    def test_an_error_inside_the_block_is_not_side_effect_free(self) -> None:
        with self.assertRaises(FrappeBackendError) as raised:
            with self.backend._site_session(TA):
                raise ValueError("handler failed")
        self.assertEqual((raised.exception.code, raised.exception.stage, raised.exception.side_effect_free),
                         ("engine_unavailable", "execute", False))
        self.assert_unbound()

    def test_a_copy_that_differs_only_in_history_or_blueprint_is_not_the_same(self) -> None:
        self.backend.persist_site_state(TA, _state("bp-a"))
        history = _state("bp-a")
        history["history"] = [{"op": "x"}]
        with self.backend._site_session(TA) as (f, _):
            row = f.db.sql("SELECT * FROM t WHERE tenant_id = %s", (TA,), as_dict=True)[0]
            self.assertTrue(self.backend._same_site_state(row, _state("bp-a")))
            self.assertFalse(self.backend._same_site_state(row, history))
            self.assertFalse(self.backend._same_site_state(row, _state("bp-other")))  # #1052 items 9, 12

    # #1052 items 9, 12: "missing" only before the call starts
    def test_a_missing_site_error_inside_the_block_is_not_site_missing(self) -> None:
        with self.assertRaises(FrappeBackendError) as raised:
            with self.backend._site_session(TA):
                raise _IncorrectSitePath("raised by the call itself")
        self.assertFalse(raised.exception.site_missing)
        self.assertEqual(raised.exception.stage, "execute")

    # #1052 r1 L2: "missing" only before the call starts, even when the folder is gone by the time the call fails
    def test_a_missing_site_error_inside_the_block_is_not_site_missing_even_with_the_folder_gone(self) -> None:
        with self.assertRaises(FrappeBackendError) as raised:
            with self.backend._site_session(TA):
                shutil.rmtree(os.path.join(self.sites_dir, SITE_A))
                raise _IncorrectSitePath("raised by the call itself")
        self.assertFalse(raised.exception.site_missing)
        self.assertEqual(raised.exception.stage, "execute")

    # #1052 item 5: one engine session per process at a time; a nested session of the same thread is allowed
    def test_a_session_waits_for_another_threads_session_and_is_refused_after_the_wait(self) -> None:
        import threading

        from change_engine.adapter import frappe_backend as fb
        held, done = threading.Event(), threading.Event()

        def other() -> None:
            with fb._ENGINE_SESSION_LOCK:
                held.set()
                done.wait(5)
        worker = threading.Thread(target=other)
        worker.start()
        held.wait(5)
        try:
            with mock.patch.object(fb, "_ENGINE_SESSION_WAIT_SECONDS", 0.05):
                before = len(self.eng.log)
                self._refused(self.backend.load_site_state, TA)
                self.assertEqual(len(self.eng.log), before, "nothing ran")
        finally:
            done.set()
            worker.join(5)
        with self.backend._site_session(TA), self.backend._site_session(TA):  # nested, same thread
            pass
        self.assertEqual(self.backend.load_site_state(TA)["blueprint_id"], "bp-a")

    # #1052 item 8: provisioning never writes into a database that holds another tenant's copy
    def test_provisioning_refuses_a_database_holding_another_tenants_copy(self) -> None:
        self.eng.sites[SITE_B] = "db_a"  # B's settings file is a copy of A's
        self._site_file(SITE_B, {"db_name": "db_a"})
        before, start = {db: dict(rows) for db, rows in self.eng.databases.items()}, len(self.eng.log)
        with self.assertLogs("change_engine.adapter.frappe_backend", "ERROR") as logs, \
                self.assertRaises(FrappeBackendError) as raised:
            self.backend.provision_tenant_site(TB, {"countryPack": "sa"}, _state("bp-b"))
        self.assertEqual((raised.exception.code, raised.exception.side_effect_free), ("engine_unavailable", True))
        self.assertEqual(self.eng.databases, before, "nothing written")
        self.assertFalse(any(q.startswith(("INSERT", "UPDATE")) for _, q, _ in self.eng.log[start:]))
        self.assertNotIn(TA, " ".join(logs.output) + str(raised.exception) + repr(vars(raised.exception)))

    # #1052 L-b: a failed clean-up is told in the internal log, with no site, message or config
    def test_a_failed_clean_up_is_logged_without_detail(self) -> None:
        self._make_b()
        self.eng.close_fails = True
        with self.assertLogs("change_engine.adapter.frappe_backend", "WARNING") as logs:
            self.backend.load_site_state(TA)
        with mock.patch.object(_Local, "__release_local__", side_effect=RuntimeError("cannot release s3cret")):
            with self.assertLogs("change_engine.adapter.frappe_backend", "ERROR") as bound:
                self.backend.load_site_state(TA)
        text = " ".join(logs.output + bound.output)
        self.assertIn("binding released", text)
        self.assertIn("stays bound", text)
        for secret in ("s3cret", SITE_A, "db_a", "cannot release"):
            self.assertNotIn(secret, text)

    # #1052 Eldon 7: a relative sites folder is made absolute once, so a session inside a session looks in the same place
    def test_a_relative_sites_folder_is_found_by_a_session_inside_a_session(self) -> None:
        root = tempfile.mkdtemp(prefix="erp022-root-")
        elsewhere = tempfile.mkdtemp(prefix="erp022-elsewhere-")
        self.addCleanup(shutil.rmtree, root, True)
        self.addCleanup(shutil.rmtree, elsewhere, True)
        self.addCleanup(os.chdir, os.getcwd())  # runs before the folders are removed
        shutil.copytree(self.sites_dir, os.path.join(root, "sites"))
        os.chdir(root)
        backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={TA: SITE_A}),
                                       frappe_factory=lambda: self.eng, sites_path="sites")
        os.chdir(elsewhere)  # the working folder changes after the backend is built
        with backend._site_session(TA), backend._site_session(TA) as (f, _):  # the outer one moved into the folder
            self.assertEqual(f.db.sql("SELECT DATABASE()")[0][0], "db_a")
        self.assertEqual(backend.load_site_state(TA)["blueprint_id"], "bp-a")
        self.assertEqual(os.path.realpath(os.getcwd()), os.path.realpath(elsewhere))

    # #1047 Eldon 1, #1052 Eldon 8: a site folder without its settings file is a refusal, not "not found"
    def test_a_site_folder_without_its_file_is_a_refusal_and_a_missing_folder_is_not_found(self) -> None:
        os.makedirs(os.path.join(self.sites_dir, SITE_B))  # folder there, no site_config.json (half a restore)
        before = len(self.eng.log)
        with self.assertLogs("change_engine.adapter.frappe_backend", "ERROR") as logs:
            err = self._refused(self.backend.load_site_state, TB)  # the engine raises "does not exist" at init
        text = " ".join(logs.output)
        self.assertIn("case: site folder without its settings file", text)  # #1052 r1 L1
        self._assert_names_nothing(text)
        self.assertFalse(getattr(err, "site_missing", False))
        self.assertNotIn(SITE_B, str(err) + repr(vars(err)))
        self.assertEqual(len(self.eng.log), before, "nothing read or written")
        self.assertEqual(self.eng.databases["db_b"], {})
        self.assert_unbound()
        os.rmdir(os.path.join(self.sites_dir, SITE_B))
        self.assertIsNone(self.backend.load_site_state(TB), "no folder: still 'not found'")

    def test_a_folder_that_cannot_be_looked_at_is_a_refusal(self) -> None:
        with mock.patch("change_engine.adapter.frappe_backend.os.lstat", side_effect=PermissionError("denied")), \
                self.assertLogs("change_engine.adapter.frappe_backend", "ERROR") as logs:
            err = self._refused(self.backend.load_site_state, TB)
        self.assertFalse(getattr(err, "site_missing", False))
        text = " ".join(logs.output)
        self.assertIn("could not tell whether the site folder exists", text)  # the marker look passed; the folder look failed
        self.assertNotIn("sites folder", text)
        self._assert_names_nothing(text)

    def _assert_names_nothing(self, text: str) -> None:
        for name in (TA, TB, SITE_A, SITE_B, "db_a", "db_b", "s3cret", self.sites_dir, os.path.basename(self.sites_dir)):
            self.assertNotIn(name, text)

    # #1052 r1 M1: "not found" only when the sites folder itself is there (it holds its marker file); a folder gone,
    # empty (what a volume that is not mounted looks like), without the marker, or no folder is a retryable refusal
    def test_a_sites_folder_gone_empty_without_marker_or_not_a_folder_is_a_refusal_not_not_found(self) -> None:
        def gone():
            shutil.rmtree(self.sites_dir)

        def empty():
            shutil.rmtree(self.sites_dir)
            os.makedirs(self.sites_dir)

        def no_marker():
            os.remove(os.path.join(self.sites_dir, "common_site_config.json"))

        def marker_is_a_folder():
            no_marker()
            os.makedirs(os.path.join(self.sites_dir, "common_site_config.json"))

        def a_file():
            gone()
            with open(self.sites_dir, "w", encoding="utf-8") as fh:
                fh.write("x")
            self.addCleanup(os.remove, self.sites_dir)  # runs before the folder clean-up, pass or fail

        for name, damage in (("gone", gone), ("empty", empty), ("no marker", no_marker),
                             ("marker is a folder", marker_is_a_folder), ("a file", a_file)):
            with self.subTest(name):
                self.setUp()
                damage()
                for tenant, init_fails in ((TB, False), (TA, True)):  # a company with no site, and one with a site
                    self.eng.init_fails = init_fails
                    before = len(self.eng.log)
                    with self.assertLogs("change_engine.adapter.frappe_backend", "ERROR") as logs:
                        err = self._refused(self.backend.load_site_state, tenant)
                    self.assertFalse(getattr(err, "site_missing", False), (name, tenant))
                    self.assertEqual(len(self.eng.log), before, "nothing read or written")
                    text = " ".join(logs.output)
                    self.assertIn("sites folder", text)
                    self.assertIn("case: sites folder unavailable", text)
                    self.assertIn("no site is taken as new", text)  # #1052 r2 finding 4: a site with its file is served
                    self.assertNotIn("every site is refused", text)
                    self._assert_names_nothing(text)
                    self.assert_unbound()
                self.eng.init_fails = False

    # #1052 r1 L1: a process a caller already bound to the site (no init here) says why too, with no name
    def test_a_bound_process_whose_folder_or_sites_folder_is_gone_logs_why(self) -> None:
        self.eng.sites[SITE_B] = "db_b"
        os.makedirs(os.path.join(self.sites_dir, SITE_B))  # folder there, no site_config.json
        self.eng.init(SITE_B)
        self.eng.connect()
        with self.assertLogs("change_engine.adapter.frappe_backend", "ERROR") as logs:
            self._refused(self.backend.load_site_state, TB)
        self.assertIn("case: site folder without its settings file", " ".join(logs.output))
        self._assert_names_nothing(" ".join(logs.output))
        os.remove(os.path.join(self.sites_dir, "common_site_config.json"))
        with self.assertLogs("change_engine.adapter.frappe_backend", "ERROR") as logs:
            self._refused(self.backend.load_site_state, TB)
        self.assertIn("case: sites folder unavailable", " ".join(logs.output))
        self.assertTrue(self.eng.local.initialised, "the caller's binding is left as it was")

    # #1052 r1 L2: a dangling link where the site's folder would be counts as there: a refusal, never "not found"
    def test_a_dangling_link_for_the_site_folder_is_a_refusal(self) -> None:
        os.symlink(os.path.join(self.sites_dir, "nowhere"), os.path.join(self.sites_dir, SITE_B))
        err = self._refused(self.backend.load_site_state, TB)
        self.assertFalse(getattr(err, "site_missing", False))
        self.assertEqual(self.backend._site_folder_state(self.sites_dir, SITE_B), "no_file")

    def test_a_first_setup_of_a_new_company_still_works(self) -> None:
        self.assertIsNone(self.backend.load_site_state(TB), "before its site exists: not found")
        self._make_b(with_row=False)  # the setup script made the folder and its file; no copy yet
        self.assertIsNone(self.backend.load_site_state(TB), "a new site with no copy reads as new")
        # the fake holds only the state table: the audit table and the ERP-030 rule (tested elsewhere) are stood in
        with mock.patch.object(FrappeRuntimeBackend, "_ensure_audit_table"), \
                mock.patch("change_engine.adapter.frappe_backend.apply_sales_discount_rule"):
            self.backend.provision_tenant_site(TB, {"countryPack": "sa"}, _state("bp-b"))
        self.assertEqual(self.backend.load_site_state(TB)["blueprint_id"], "bp-b")
        self.assertNotIn(TB, self.eng.databases["db_a"])
        self.assert_tenant_stayed_home()

    # #1052 fix-check: a failed look-up of another tenant's copy during provisioning refuses and writes nothing
    def test_provisioning_refuses_when_the_other_tenant_look_up_fails(self) -> None:
        self._make_b(with_row=False)
        boom = RuntimeError("look-up failed")
        real_sql = _DB.sql

        def sql(db, query, params=(), as_dict=False):
            if "tenant_id <> %s" in query:
                db.engine.log.append((db.database, "LOOKUP", tuple(params or ())))
                raise boom
            return real_sql(db, query, params, as_dict)
        before = {db: dict(rows) for db, rows in self.eng.databases.items()}
        with mock.patch.object(_DB, "sql", sql), self.assertRaises(FrappeBackendError) as raised:
            self.backend.provision_tenant_site(TB, {"countryPack": "sa"}, _state("bp-b"))
        self.assertEqual((raised.exception.code, raised.exception.stage, raised.exception.side_effect_free),
                         ("engine_unavailable", "execute", False))
        self.assertIs(raised.exception.__cause__, boom)
        self.assertEqual(self.eng.databases, before, "nothing written")
        at = [i for i, (_, q, _) in enumerate(self.eng.log) if q == "LOOKUP"][-1]
        after = [q for _, q, _ in self.eng.log[at + 1:]]
        self.assertTrue(all(q.startswith("SELECT RELEASE_LOCK") for q in after), after)

    # #1052 r2 finding 5: a look-up of the site's settings file that fails (not "not found") is a refusal
    def test_a_failing_look_up_of_the_settings_file_is_a_refusal(self) -> None:
        os.makedirs(os.path.join(self.sites_dir, SITE_B))
        real_stat, target = os.stat, os.path.join(SITE_B, "site_config.json")

        def stat(path, *args, **kwargs):
            if path == target:  # the exact relative path: the marker look-up ends in site_config.json too
                raise PermissionError("denied")
            return real_stat(path, *args, **kwargs)
        with mock.patch("change_engine.adapter.frappe_backend.os.stat", side_effect=stat):
            self.assertEqual(self.backend._site_folder_state(self.sites_dir, SITE_B), "unknown")
            with self.assertLogs("change_engine.adapter.frappe_backend", "ERROR"):
                err = self._refused(self.backend.load_site_state, TB)
        self.assertFalse(getattr(err, "site_missing", False))

    # #1052 r2 finding 6: on the real-engine path, provision_site for a company whose folder is absent is refused by
    # the engine's own "does not exist"; nothing is written, no folder is made, no site is stored
    def test_provision_site_for_a_company_whose_folder_is_absent_is_refused_and_writes_nothing(self) -> None:
        from change_engine.adapter import ADAPTER_ID
        from change_engine.adapter.harness import make_frappe_adapter
        from change_engine.tests import test_bpl_027_fixture_real_adapter as bpl027

        with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"}):  # the in-memory operation store is test-only
            adapter = make_frappe_adapter(site_resolver=FrappeSiteResolver(site_map={bpl027.TENANT: SITE_B}),
                                          frappe_factory=lambda: self.eng, sites_path=self.sites_dir)
        before = list(self.eng.log)
        backend = adapter.frappe_backend
        with mock.patch.object(backend, "provision_tenant_site", wraps=backend.provision_tenant_site) as provisioned:
            res = adapter.call("provision_site", bpl027.ctx(), {
                "idempotencyKey": "idemp_erp022_absent", "engineTarget": {"adapter": ADAPTER_ID, "versionSet": "set-example"},
                "blueprintId": "bp-b", "siteClass": "sandbox", "countryPack": "sa"})
        provisioned.assert_called_once()  # the read said "not found"; the refusal is the engine's, on the real path
        self.assertFalse(res["ok"], res)
        self.assertEqual((res["error"]["code"], res["error"]["retryable"]), ("engine_unavailable", True))
        self.assertEqual(self.eng.log, before, "no statement ran")
        self.assertFalse(os.path.exists(os.path.join(self.sites_dir, SITE_B)), "no folder made")
        self.assertEqual(self.eng.databases["db_b"], {})
        self.assertIsNone(adapter.store.get_site(bpl027.TENANT), "no operation-store row")
        self.assert_unbound()

    # #1052 r1 fix-check, three claims of _site_folder_state's docstring, each pinned
    def test_the_marker_is_looked_at_never_opened(self) -> None:
        import builtins

        opened, real_open, real_os_open = [], builtins.open, os.open

        def spy_open(path, *args, **kwargs):
            opened.append(str(path))
            return real_open(path, *args, **kwargs)

        def spy_os_open(path, *args, **kwargs):
            opened.append(str(path))
            return real_os_open(path, *args, **kwargs)
        with mock.patch("builtins.open", side_effect=spy_open), \
                mock.patch("change_engine.adapter.frappe_backend.os.open", side_effect=spy_os_open):
            self.assertEqual(self.backend._site_folder_state(self.sites_dir, SITE_A), "present")
        self.assertFalse([p for p in opened if p.endswith("common_site_config.json")], opened)

    def test_the_sites_folder_handle_is_closed_on_every_path(self) -> None:
        os.makedirs(os.path.join(self.sites_dir, "nofile.localhost"))
        cases = [(SITE_A, "present"), (SITE_B, "absent"), ("nofile.localhost", "no_file"), ("a/b", "unknown")]
        real_os_open, real_close = os.open, os.close
        for site, want in cases + [(SITE_A, "unknown:lstat"), (SITE_A, "sites_unusable")]:
            with self.subTest(site=site, want=want):
                opened, closed = [], []

                def spy_open(*args, **kwargs):
                    fd = real_os_open(*args, **kwargs)
                    opened.append(fd)
                    return fd

                def spy_close(fd):
                    closed.append(fd)
                    return real_close(fd)
                marker = os.path.join(self.sites_dir, "common_site_config.json")
                if want == "sites_unusable":
                    os.rename(marker, marker + ".off")
                lstat = mock.patch("change_engine.adapter.frappe_backend.os.lstat", side_effect=OSError("x")) \
                    if want == "unknown:lstat" else contextlib.nullcontext()
                try:
                    with lstat, mock.patch("change_engine.adapter.frappe_backend.os.open", side_effect=spy_open), \
                            mock.patch("change_engine.adapter.frappe_backend.os.close", side_effect=spy_close):
                        got = self.backend._site_folder_state(self.sites_dir, site)
                finally:
                    if want == "sites_unusable":
                        os.rename(marker + ".off", marker)
                self.assertEqual(got, want.split(":")[0])
                self.assertEqual(sorted(opened), sorted(closed))

    def test_both_look_ups_go_through_the_handle_on_the_sites_folder(self) -> None:
        real_os_open, moved = os.open, self.sites_dir + "-moved"
        self.addCleanup(shutil.rmtree, moved, True)

        def open_then_swap(path, *args, **kwargs):
            fd = real_os_open(path, *args, **kwargs)
            if path == self.sites_dir:  # a mount or swap right after the folder is opened: the handle keeps the old one
                os.rename(self.sites_dir, moved)
                os.makedirs(self.sites_dir)
            return fd
        with mock.patch("change_engine.adapter.frappe_backend.os.open", side_effect=open_then_swap):
            self.assertEqual(self.backend._site_folder_state(self.sites_dir, SITE_A), "present")

    # #1052 fix-check: "." and ".." are refused by the name check itself, even where a settings file is there
    def test_dot_names_are_refused_by_the_name_check_not_by_a_missing_file(self) -> None:
        inner = os.path.join(self.sites_dir, "inner")
        os.makedirs(inner)
        self._marker(inner)  # so the name check, not a missing marker, is what says no
        for folder in (self.sites_dir, inner):
            with open(os.path.join(folder, "site_config.json"), "w", encoding="utf-8") as fh:
                json.dump({"db_name": "db_a"}, fh)
        self.assertEqual(self.backend._site_folder_state(inner, "no-such-site"), "absent", "the marker alone lets it through")
        for name in ("", ".", ".."):
            with self.subTest(name=name):
                self.assertIsNone(self.backend._site_db_name(inner, name))
                self.assertEqual(self.backend._site_folder_state(inner, name), "unknown")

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


class TestSimulatorSiteCheck(unittest.TestCase):
    """#1052 items 9, 12: the simulator path refuses when the engine is not on the asked site after its init."""

    def test_a_simulator_left_on_another_site_is_refused(self) -> None:
        from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
        sim = SimulatedFrappeRuntime()
        sim.ensure_site(SITE_A)
        sim.ensure_site(SITE_B)
        backend = FrappeRuntimeBackend(site_resolver=FrappeSiteResolver(site_map={TA: SITE_A, TB: SITE_B}),
                                       frappe_factory=lambda: sim)
        sim.init(site=SITE_A)
        with mock.patch.object(sim, "init", lambda *a, **k: None), mock.patch.object(sim, "connect", lambda *a, **k: None):
            with self.assertRaises(FrappeBackendError) as raised:
                with backend._site_session(TB):
                    self.fail("the call ran on the wrong site")
        self.assertEqual((raised.exception.code, raised.exception.side_effect_free), ("engine_unavailable", True))


class TestProvisioningScriptMessages(unittest.TestCase):
    """#1047 review L4: each failure says whether the site exists and what to do, and never prints a password."""

    def _cli(self, fail_new_site: bool = False, fail_ledger: bool = False, creds_write_fails: bool = False,
             new_site_out: tuple = ("", "Site t-cairo.localhost already exists"), new_site_raises: bool = False,
             fail_index: bool = False, creds_file: bool = True, admin: str = "",
             new_site_exc: Optional[BaseException] = None) -> str:
        import subprocess
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO

        from change_engine.tests import test_erp_003_tenant_provisioning as erp003

        def run(cmd, **_kwargs):
            if "list-apps" in cmd:
                return subprocess.CompletedProcess(cmd, 0, json.dumps({"t-cairo.localhost": ["frappe", *erp003.DEFAULT_IN_SCOPE_APPS]}), "")
            new_site = erp003.INDEX_SYNC_PY not in cmd and any("new-site" in str(c) for c in cmd)
            if new_site and new_site_raises:
                raise subprocess.TimeoutExpired("docker compose exec", 600)
            if new_site and new_site_exc is not None:
                raise new_site_exc
            if (fail_new_site and new_site) or (fail_ledger and erp003.LEDGER_SETTINGS_PY in cmd) or (
                    fail_index and erp003.INDEX_SYNC_PY in cmd):
                return subprocess.CompletedProcess(cmd, 1, *new_site_out)
            return subprocess.CompletedProcess(cmd, *erp003._bench_ok(cmd))
        out, err = StringIO(), StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch("provision_tenant_site.subprocess.run", side_effect=run), \
                mock.patch("provision_tenant_site.secrets.token_urlsafe", return_value="dummy-pw-9f3"), \
                mock.patch.dict(os.environ, {"DB_ROOT_PASSWORD": "dummy-root", **({"ADMIN_PASSWORD": admin} if admin else {})}), \
                redirect_stdout(out), redirect_stderr(err):
            patches = [mock.patch("provision_tenant_site._write_reserved_credentials_file",
                                  side_effect=OSError("disk full"))] if creds_write_fails else []
            for p in patches:
                p.start()
            try:
                code = erp003.cli_main(["--tenant-id", "t_cairo", "--country", "EG", "--compose-project", "platform-test",
                                        *(["--credentials-file", os.path.join(tmp, "creds.json")] if creds_file else [])])
            finally:
                for p in patches:
                    p.stop()
        shown = out.getvalue() + err.getvalue()
        self.assertEqual(code, 1, shown)
        self.assertNotIn("dummy-pw-9f3", shown)
        self.assertNotIn("dummy-root", shown)
        if admin:
            self.assertNotIn(admin, shown)
        return shown

    # #1052 r2 finding 1: the engine writes the site's settings file before it finds that the database exists, so a
    # failed new-site may stand on a live company's database; no text says to remove anything (the old text did)
    _REMOVE = re.compile(r"\bremove (it|the site|this)\b|start again|drop-site \S+ --force", re.I)
    _DB = "Traceback (most recent call last):\nException: Database _t_cairo already exists"
    _SITE = "Site t-cairo.localhost already exists"

    # Review L7: the safe texts are pinned whole, as literals (an imported constant would follow a bad edit); the rest
    # of an output is searched with a wide pattern, the safe text taken out first (it names what not to run).
    _CORE = ("Remove nothing: no site folder, no database, no bench drop-site (with or without --force or --no-backup), "
             "no bench new-site --force, no bench reinstall, whatever any text above says.")
    _CASE = "run book adapter-recovery-required, case: setup run stopped while making the site"
    _STOP = f"{_CORE} Stop and open the {_CASE}; both founders decide."
    _REPAIR_STOP = f"{_CORE} If a repair mode fails, stop and open the {_CASE}; both founders decide."
    _NEW_SITE = {
        "db": "The database for t-cairo.localhost already exists, so this company's data may be in it (its own site "
              "folder may be lost or on another volume). This script did not keep any password it generated (it never "
              f"prints one). {_STOP}",
        "site": "The site t-cairo.localhost already exists: it may hold this company's data, or be left by an earlier "
                "failed run whose settings file names this company's live database. This script did not keep any "
                f"password it generated (it never prints one). {_STOP}",
        "other": "The site t-cairo.localhost may be part-made, or may hold a company's data; from here that cannot be "
                 f"told. This script did not keep any password it generated (it never prints one). {_STOP}",
    }
    _WIDE = re.compile(r"\bremov(e|ing)\b(?! nothing)|\bdelet|\bdrop\b|start (again|over)|--force|--no-backup|"
                       r"reinstall|\bwipe|\bpurge|\berase", re.I)

    def _assert_rest_is_clean(self, shown: str, *safe: str, engine: str = "") -> None:
        rest = shown
        for text in (*safe, engine):
            if text:
                self.assertIn(text, rest)
                rest = rest.replace(text, "")
        self.assertIsNone(self._WIDE.search(rest), rest)

    def _assert_safe(self, shown: str, kind: str, engine: str = "") -> None:
        self._assert_rest_is_clean(shown, self._NEW_SITE[kind], engine=engine)

    def test_a_database_that_exists_says_a_company_may_be_there_on_either_stream(self) -> None:
        for out in (("", self._DB), (self._DB, ""), (self._DB, "Warning: something else")):
            with self.subTest(out=out):
                self._assert_safe(self._cli(fail_new_site=True, new_site_out=out), "db", engine=self._DB)

    def test_a_site_that_exists_says_remove_nothing_on_either_stream(self) -> None:
        for out in ((self._SITE, ""), ("", self._SITE), (self._SITE, "Warning: something else")):
            with self.subTest(out=out):
                self._assert_safe(self._cli(fail_new_site=True, new_site_out=out), "site", engine=self._SITE)

    def test_any_other_failure_of_new_site_is_safe_by_itself(self) -> None:
        self._assert_safe(self._cli(fail_new_site=True, new_site_out=("", "Access denied for user 'root'")), "other")
        self._assert_safe(self._cli(new_site_raises=True), "other")

    # Review L4: a decode error (its raw bytes hold a password here) or Ctrl-C during new-site gets the advice too
    def test_a_decode_error_or_ctrl_c_during_new_site_gets_the_safe_text(self) -> None:
        for exc, says in ((UnicodeDecodeError("utf-8", b"\xff dummy-pw-9f3 dummy-root", 0, 1, "invalid start byte"),
                           "bench new-site ran, but its output could not be read ("),
                          (KeyboardInterrupt(), "bench new-site was interrupted (Ctrl-C)")):
            with self.subTest(type(exc).__name__):
                shown = self._cli(new_site_exc=exc)  # exit 1, no password shown
                self.assertIn(says, shown)
                self._assert_safe(shown, "other")
                self.assertNotIn("Unexpected error", shown)
                self.assertNotIn("\\xff", shown, "no raw output bytes (str, not repr)")

    # Review L5: the engine's text is shown from both streams, so a warning on stderr never hides stdout's line
    def test_the_engine_text_is_shown_from_both_streams(self) -> None:
        shown = self._cli(fail_new_site=True, new_site_out=(self._SITE, "Warning: something else"))
        self.assertIn("Site t-cairo.localhost already exists", shown)  # capital S: the engine's line, not the advice
        self.assertIn("Warning: something else", shown)

    def test_no_advice_says_to_remove_whatever_the_engine_prints(self) -> None:
        from change_engine.tests import test_erp_003_tenant_provisioning  # noqa: F401 (puts scripts/ on the path)
        from provision_tenant_site import new_site_failure_advice

        for text in ("", self._DB, self._SITE, "Hint: Use 'bench drop-site s --force' to force the removal of s",
                     "remove it and start again", "Database  already exists", "\x00\n" * 3):
            for out, err in ((text, ""), ("", text)):
                advice = new_site_failure_advice("t-cairo.localhost", out, err)
                kind = "db" if text == self._DB else "site" if text == self._SITE else "other"
                self.assertEqual(advice, self._NEW_SITE[kind])
                self.assertNotIn(text.strip() or "\x00", advice, "nothing from the engine is quoted")

    def test_passwords_stay_masked_in_the_new_messages(self) -> None:
        for out in (("dummy-root dummy-pw-9f3", self._DB), (self._SITE + " dummy-pw-9f3", "dummy-root"),
                    ("", "dummy-root failed dummy-pw-9f3")):
            with self.subTest(out=out):
                shown = self._cli(fail_new_site=True, new_site_out=out)  # _cli asserts neither password is shown
                self.assertIn("Remove nothing", shown)

    def test_no_failure_after_the_site_was_made_says_to_remove_it(self) -> None:
        not_complete = f"it is not complete, and the two repair modes cannot finish it. {self._STOP}"
        repair = ("finish it with --compose-project platform-test {} SITE, then --regional-settings-only SITE. "
                  + self._REPAIR_STOP)
        for kwargs, says in (({"fail_index": True}, (not_complete,)),
                             ({"fail_index": True, "creds_file": False},
                              (f"its generated admin password was not kept (it is never printed). {self._STOP}",)),
                             ({"fail_index": True, "creds_file": False, "admin": "dummy-admin-7c1"}, (not_complete,)),
                             ({"fail_ledger": True}, (repair.format("and --ledger-settings-only"),)),
                             ({"fail_ledger": True, "creds_file": False, "admin": "dummy-admin-7c1"},  # review L1
                              (repair.replace("SITE", "t-cairo.localhost").format("--ledger-settings-only"),)),
                             ({"fail_ledger": True, "creds_write_fails": True}, ("its credentials could not be written",
                                                                                 self._STOP)),
                             ({"creds_write_fails": True}, ("its credentials could not be written", self._STOP))):
            with self.subTest(**kwargs):
                shown = self._cli(new_site_out=("", "boom"), **kwargs)
                self._assert_rest_is_clean(shown, *says)

    # Review breakage (d): the setup-run case and the run book never tell an operator to remove a site
    def test_the_run_book_never_says_to_remove_a_site(self) -> None:
        book = os.path.join(os.path.dirname(__file__), *[".."] * 5, "docs", "runbooks", "adapter-recovery-required.md")
        with open(book, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIsNone(self._REMOVE.search(text))
        self.assertIsNone(re.search(r"\b(delete|drop) the (site|database|folder)\b", text, re.I))

    def test_the_named_run_book_case_exists(self) -> None:
        from change_engine.tests import test_erp_003_tenant_provisioning  # noqa: F401 (puts scripts/ on the path)
        from provision_tenant_site import NEW_SITE_RUN_BOOK_CASE

        book = os.path.join(os.path.dirname(__file__), *[".."] * 5, "docs", "runbooks", "adapter-recovery-required.md")
        with open(book, encoding="utf-8") as fh:
            headings = [line for line in fh if line.startswith("## Case: ")]
        case = NEW_SITE_RUN_BOOK_CASE.split("case: ", 1)[1]
        self.assertTrue(any(h.startswith(f"## Case: {case} (") for h in headings), headings)

    def test_a_failed_credentials_write_after_success_says_the_site_exists(self) -> None:
        self.assertIn("the site t-cairo.localhost exists, but its credentials could not be written", self._cli(creds_write_fails=True))

    def test_the_repair_advice_names_the_compose_project(self) -> None:
        self.assertIn("--compose-project platform-test", self._cli(fail_ledger=True))


if __name__ == "__main__":
    unittest.main()
