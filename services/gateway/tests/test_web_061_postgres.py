"""WEB-061: the store of the public links on PostgreSQL, through the store's own login.

The server comes from PUBLIC_LINKS_PG_PORT and PUBLIC_LINKS_PG_PASSWORD (its `postgres` administrator, on 127.0.0.1).
Use an empty, disposable one: databases and roles are made on it. Without one the tests are skipped; REQUIRE_PG_TESTS=1
(.github/workflows/public-port.yml) makes that an error."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import logging
import os
from pathlib import Path
import secrets
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gateway.public_links import PostgresLinkStore, PublicLinksUnavailable  # noqa: E402
from gateway.public_links.store import FUNCTIONS  # noqa: E402

MIGRATION = Path(__file__).resolve().parents[1] / "public_links" / "migrations" / "0001_public_links.sql"
TABLES = ("store_region", "link", "document_revision", "document", "acceptance", "opt_out", "storefront",
          "seen_request", "audit")
N1, N2 = "nonceAAAAAA1", "nonceBBBBBB2"
AT = datetime(2030, 1, 1, tzinfo=timezone.utc)
TARGET = {"pay": "INV-1", "unsubscribe": "CON-1", "accept": "DOC-1"}
DB: "Database"


def missing() -> str | None:
    try:
        import asyncpg  # noqa: F401
    except ImportError:
        return "asyncpg is not installed (services/gateway/requirements.txt)"
    named = os.environ.get("PUBLIC_LINKS_PG_PORT") and os.environ.get("PUBLIC_LINKS_PG_PASSWORD")
    return None if named else "no PostgreSQL server: set PUBLIC_LINKS_PG_PORT and PUBLIC_LINKS_PG_PASSWORD"


class Database:
    """One migrated database stamped `r1`, with a login for the public pages and one for the company side."""

    def __init__(self) -> None:
        self.port, self.name = int(os.environ["PUBLIC_LINKS_PG_PORT"]), f"web061_{secrets.token_hex(6)}"
        self.password = secrets.token_hex(16)
        self.admin(f"CREATE DATABASE {self.name}", database="postgres")
        self.admin(MIGRATION.read_text(encoding="utf-8"), script=True)
        self.admin("INSERT INTO gateway_public.store_region (region) VALUES ('r1')")
        for role in ("runtime", "issuer"):
            self.admin(f"CREATE ROLE {self.name}_{role} LOGIN PASSWORD '{self.password}' "
                       f"IN ROLE gateway_public_{role}; GRANT CONNECT ON DATABASE {self.name} TO {self.name}_{role}", script=True)

    def login(self, role: str) -> dict:
        return {"host": "127.0.0.1", "port": self.port, "user": f"{self.name}_{role}", "password": self.password,
                "database": self.name}

    async def connect(self, role: str | None = None, database: str | None = None):
        import asyncpg

        given = self.login(role) if role else {
            "host": "127.0.0.1", "port": self.port, "user": "postgres", "database": database or self.name,
            "password": os.environ["PUBLIC_LINKS_PG_PASSWORD"]}
        return await asyncpg.connect(**given, ssl=False)

    def admin(self, sql: str, *args, script: bool = False, role: str | None = None, database: str | None = None):
        async def run():
            conn = await self.connect(role, database)
            try:
                return await conn.execute(sql) if script else await conn.fetch(sql, *args)
            finally:
                await conn.close()
        return asyncio.run(run())

    def issuer(self, function: str, *args):
        """As the company side's own login."""
        marks = ", ".join(f"${i + 1}" for i in range(len(args) + 1))
        return self.admin(f"SELECT * FROM gateway_public.{function}({marks})", "r1", *args, role="issuer")

    def one(self, sql: str, *args):
        return self.admin(sql, *args)[0][0]

    def drop(self) -> None:
        self.admin(f"DROP DATABASE {self.name} WITH (FORCE)", database="postgres")
        for role in ("runtime", "issuer"):
            self.admin(f"DROP ROLE {self.name}_{role}", database="postgres")


def setUpModule() -> None:
    global DB
    reason = missing()
    if reason and os.environ.get("REQUIRE_PG_TESTS") == "1":
        raise RuntimeError(f"REQUIRE_PG_TESTS=1, but {reason}")
    if reason:
        raise unittest.SkipTest(f"WEB-061 PostgreSQL tests skipped: {reason}")
    DB = Database()


def tearDownModule() -> None:
    if missing() is None:
        DB.drop()


class PgCase(unittest.TestCase):
    def setUp(self) -> None:
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        DB.admin("SET session_replication_role = replica; TRUNCATE "
                 + ", ".join(f"gateway_public.{t}" for t in TABLES if t != "store_region"), script=True)
        self.store = self.open()

    def open(self, **kw) -> PostgresLinkStore:
        """A store with connections of its own: one gateway process."""
        kw = {"region": "r1", "connect_args": lambda: DB.login("runtime"), "timeout_s": 10, **kw}
        store = PostgresLinkStore(**kw)
        self.addCleanup(store.close)
        return store

    def claimed(self, store=None) -> str:
        request_id = secrets.token_urlsafe(16)
        self.assertIs((store or self.store).claim_request(request_id, "g1"), True)
        return request_id

    def show(self, ref, store=None):
        return tuple((store or self.store).accept_document(self.claimed(store), ref))

    def shop(self, slug="shop", store=None) -> str:
        return (store or self.store).storefront(self.claimed(store), slug)

    def status(self, operation, ref, nonce=N1, store=None, **more) -> str:
        if operation == "accept-document":
            return self.show(ref, store)[0]
        if operation == "accept":
            more = {"page_at": AT, "version": "rev-1", "locale": "ar", "link_kid": "a1", **more}
        return getattr(store or self.store, operation)(self.claimed(store), ref, nonce, **more)

    def link(self, tenant, kind, target, life=timedelta(days=1)) -> str:
        return DB.issuer("issue_link", "u_1", tenant, kind, target, datetime.now(timezone.utc) + life)[0][0]

    def document(self, tenant="t_a", document="DOC-1", version="rev-1", title="Synthetic terms") -> None:
        DB.issuer("publish_document", "u_1", tenant, document, version, title)

    def each_kind(self, tenant="t_a") -> dict[str, str]:
        self.document(tenant)
        return {operation: self.link(tenant, kind, TARGET[kind])
                for operation, kind in (("unsubscribe",) * 2, ("accept",) * 2, ("accept-document", "accept"))}

    def assert_nothing_recorded(self) -> None:
        counts = "SELECT (SELECT count(*) FROM gateway_public.acceptance) + (SELECT count(*) FROM gateway_public.opt_out)"
        self.assertEqual(DB.one(counts), 0)

    def at_once(self, calls) -> list:
        """Runs the calls, each on a store of its own, and lets none pass the link until all of them wait for it."""
        stores = [self.open() for _ in calls]

        async def hold():
            conn = await DB.connect()
            try:
                await conn.execute("BEGIN; SELECT FROM gateway_public.link FOR UPDATE")
                with ThreadPoolExecutor(len(calls)) as pool:
                    running = [pool.submit(call, store) for call, store in zip(calls, stores)]
                    end = time.monotonic() + 8
                    while await conn.fetchval("SELECT count(*) FROM pg_stat_activity WHERE datname = $1 AND "
                                              "application_name = 'gateway_public' AND wait_event_type = 'Lock'",
                                              DB.name) < len(calls):
                        if time.monotonic() > end:
                            raise AssertionError("the calls never waited together")
                        await conn.execute("SELECT pg_stat_clear_snapshot()")
                        await asyncio.sleep(0.02)
                    await conn.execute("COMMIT")
                    return [r.result() for r in running]
            finally:
                await conn.close()
        return asyncio.run(hold())


class RightsTests(PgCase):
    def test_the_public_login_runs_its_functions_and_nothing_else(self):
        runs = """SELECT p.proname::text FROM pg_proc p WHERE p.pronamespace = 'gateway_public'::regnamespace
                  AND has_function_privilege(p.oid, 'EXECUTE')"""
        self.assertEqual({r[0] for r in DB.admin(runs, role="runtime")}, set(FUNCTIONS))
        self.assertEqual({r[0] for r in DB.admin(runs, role="issuer")}, {
            "issue_link", "revoke_link", "publish_document", "set_storefront", "acceptances_of", "opted_out_at"})
        self.assertEqual({r[0] for r in DB.admin("SELECT relname::text FROM pg_class WHERE relkind = 'r' AND "
                                                 "relnamespace = 'gateway_public'::regnamespace")}, set(TABLES))
        for role in ("runtime", "issuer"):
            for table in TABLES:
                for sql in (f"SELECT FROM gateway_public.{table}", f"DELETE FROM gateway_public.{table}"):
                    with self.assertRaisesRegex(Exception, "permission denied"):
                        DB.admin(sql, role=role)

    def test_a_login_with_more_rights_is_refused(self):
        user = f"{DB.name}_runtime"
        ref = self.each_kind()["unsubscribe"]
        for give, take in ((f"GRANT SELECT (ref) ON gateway_public.link TO {user}",
                            f"REVOKE SELECT (ref) ON gateway_public.link FROM {user}"),
                           (f"GRANT gateway_public_issuer TO {user}", f"REVOKE gateway_public_issuer FROM {user}"),
                           (f"ALTER ROLE {user} CREATEROLE", f"ALTER ROLE {user} NOCREATEROLE")):
            DB.admin(give, script=True)
            try:
                with self.assertRaises(PublicLinksUnavailable):
                    self.status("unsubscribe", ref, store=self.open())
            finally:
                DB.admin(take, script=True)
        self.assertEqual(self.status("unsubscribe", ref, store=self.open()), "ok")

    def test_records_are_only_added(self):
        self.assertEqual(self.status("accept", self.each_kind()["accept"]), "ok")
        for table, column in (("audit", "status"), ("acceptance", "version"), ("document_revision", "title")):
            for sql in (f"UPDATE gateway_public.{table} SET {column} = 'x'", f"DELETE FROM gateway_public.{table}",
                        f"TRUNCATE gateway_public.{table} CASCADE"):
                with self.assertRaisesRegex(Exception, "only added"):
                    DB.admin(sql, script=True)

    def test_a_store_of_another_region_and_a_server_that_is_gone_are_faults(self):
        refs, gone = self.each_kind(), {**DB.login("runtime"), "port": 1}
        for store in (self.open(region="r2"), self.open(connect_args=lambda: gone)):
            calls = [lambda: store.claim_request("r" * 22, "g1"), lambda: store.storefront(self.claimed(), "shop"),
                     lambda: store.accept_document(self.claimed(), refs["accept"]),
                     lambda: store.unsubscribe(self.claimed(), refs["unsubscribe"], N1),
                     lambda: store.accept(self.claimed(), refs["accept"], N1, page_at=AT, version="rev-1", locale="ar",
                                          link_kid=None)]
            for call in calls:
                with self.assertRaises(PublicLinksUnavailable):
                    call()
        self.assertEqual({op: self.status(op, ref) for op, ref in refs.items()}, dict.fromkeys(refs, "ok"))

    def test_a_remote_server_without_a_verified_name_is_refused_and_no_value_is_logged(self):
        logging.disable(logging.NOTSET)
        remote = {**DB.login("runtime"), "host": "db.example.test"}
        with self.assertLogs("gateway.public_links.store", "WARNING") as log, self.assertRaises(PublicLinksUnavailable):
            self.open(connect_args=lambda: remote).claim_request("r" * 22, "g1")
        self.assertEqual([r.getMessage() for r in log.records],
                         ["public link store call failed: call=claim_request error=ValueError/None"])


class TwoCompanyTests(PgCase):
    def test_the_same_ids_in_two_companies_never_meet(self):
        a, b = self.each_kind("t_a"), self.each_kind("t_b")
        self.assertEqual(self.status("unsubscribe", a["unsubscribe"]), "ok")
        self.assertIsNotNone(DB.issuer("opted_out_at", "t_a", "CON-1")[0][0])
        self.assertIsNone(DB.issuer("opted_out_at", "t_b", "CON-1")[0][0])
        self.document("t_b", version="rev-2", title="Terms of B")
        self.assertEqual(self.show(a["accept"]), ("ok", "Synthetic terms", "rev-1"))
        self.assertEqual(self.show(b["accept"]), ("ok", "Terms of B", "rev-2"))
        self.assertEqual([self.status("accept", r["accept"]) for r in (a, b)], ["ok", "stale"])
        self.assertEqual([r["ref"] for r in DB.issuer("acceptances_of", "t_a", "DOC-1")], [a["accept"]])
        self.assertEqual(DB.issuer("acceptances_of", "t_b", "DOC-1"), [])
        audited = DB.admin("SELECT tenant_id FROM gateway_public.audit WHERE ref = $1", b["accept"])
        self.assertEqual({r[0] for r in audited}, {"t_b"})

    def test_a_company_withdraws_only_its_own_link(self):
        a, b = self.each_kind("t_a"), self.each_kind("t_b")
        self.assertIs(DB.issuer("revoke_link", "u_1", "t_b", a["unsubscribe"])[0][0], False)
        self.assertEqual(self.status("unsubscribe", a["unsubscribe"]), "ok")
        self.assertIs(DB.issuer("revoke_link", "u_1", "t_a", a["unsubscribe"])[0][0], True)
        self.assertEqual([self.status("unsubscribe", r["unsubscribe"], N2) for r in (a, b)], ["unknown", "ok"])

    def test_a_shop_address_belongs_to_one_company_also_after_it_is_taken_down(self):
        def put(tenant, live):
            return DB.issuer("set_storefront", "u_1", tenant, "shop", live)[0][0], self.shop()
        self.assertEqual(self.shop(), "unknown")
        self.assertEqual([put("t_a", True), put("t_b", False), put("t_a", False), put("t_b", True)],
                         [(True, "ok"), (False, "ok"), (True, "unknown"), (False, "unknown")])

    def test_a_record_cannot_name_another_company_than_its_link(self):
        ref = self.each_kind("t_a")["unsubscribe"]
        with self.assertRaisesRegex(Exception, "foreign key"):
            DB.admin("INSERT INTO gateway_public.opt_out VALUES ($1, $2, 't_b', 'CON-1', now(), now())", ref, bytes(32))


class ReplayTests(PgCase):
    def test_five_connections_with_one_link_give_one_ok_and_one_record(self):
        refs = self.each_kind()
        for operation, table in (("unsubscribe", "opt_out"), ("accept", "acceptance")):
            got = self.at_once([lambda store, op=operation: self.status(op, refs[op], store=store)] * 5)
            self.assertEqual(sorted(got), ["ok"] + ["used"] * 4)
            self.assertEqual(DB.one(f"SELECT count(*) FROM gateway_public.{table}"), 1)
            self.assertEqual(self.status(operation, refs[operation]), "used")

    def test_one_request_id_works_once_also_on_five_connections(self):
        ref, rid = self.each_kind()["accept"], secrets.token_urlsafe(16)
        stores = [self.open() for _ in range(5)]
        with ThreadPoolExecutor(5) as pool:
            self.assertEqual(sorted(pool.map(lambda s: s.claim_request(rid, "g1"), stores)), [False] * 4 + [True])
        self.assertEqual(self.store.accept_document(rid, ref)["status"], "ok")
        replays = "SELECT count(*) FROM gateway_public.audit WHERE status = 'refused' AND reason = 'replayed'"
        self.assertEqual(DB.one(replays), 4)
        age = "UPDATE gateway_public.seen_request SET seen_at = clock_timestamp() - make_interval(secs => $1)"
        DB.admin(age, 180.0)
        self.assertIs(stores[0].claim_request(secrets.token_urlsafe(16), "g1"), True)
        self.assertIs(stores[0].claim_request(rid, "g1"), False)  # three minutes later it is still known
        DB.admin(age, 601.0)
        stores[0].claim_request(secrets.token_urlsafe(16), "g1")
        self.assertEqual(DB.one("SELECT count(*) FROM gateway_public.seen_request"), 1)

    def test_no_call_works_with_a_request_id_that_was_not_claimed(self):
        ref = self.each_kind()["unsubscribe"]
        with self.assertRaises(PublicLinksUnavailable):
            self.store.unsubscribe(secrets.token_urlsafe(16), ref, N1)
        self.assertEqual(DB.one("SELECT count(*) FROM gateway_public.opt_out"), 0)

    def test_single_use_is_keyed_on_ref_and_nonce_and_an_acceptance_starts_things_once_per_version(self):
        first = self.each_kind()["accept"]
        second = self.link("t_a", "accept", "DOC-1")
        self.assertEqual(self.status("accept", second), "ok")
        got = self.at_once([lambda store, n=n: self.status("accept", first, n, store) for n in (N1, N2)])
        self.assertEqual(got, ["ok", "ok"])
        self.document(version="rev-2")
        self.assertEqual(self.status("accept", first, "nonceCCCCCC3", version="rev-2", locale="en", link_kid=None),
                         "ok")
        rows = [r for r in DB.issuer("acceptances_of", "t_a", "DOC-1") if r["ref"] == first]
        self.assertEqual([r["version"] for r in rows], ["rev-1", "rev-1", "rev-2"])
        self.assertEqual([r["starts"] for r in rows], [True, False, True])
        self.assertEqual([(r["locale"], r["link_kid"]) for r in rows], [("ar", "a1"), ("ar", "a1"), ("en", None)])
        self.assertEqual({r["page_at"] for r in rows}, {AT})
        self.assertLess(rows[0]["at"], datetime.now(timezone.utc) + timedelta(hours=1))

    def test_a_stale_version_records_nothing_and_leaves_the_link_usable(self):
        ref = self.each_kind()["accept"]
        self.document(version="rev-2")
        self.assertEqual(self.status("accept", ref), "stale")
        self.assertEqual(DB.issuer("acceptances_of", "t_a", "DOC-1"), [])
        self.assertEqual(self.status("accept", ref, version="rev-2"), "ok")
        self.assertEqual(self.status("accept", ref), "used")

    def test_a_repeated_opt_out_counts_from_the_last_click(self):
        ref = self.each_kind()["unsubscribe"]
        self.status("unsubscribe", ref)
        before = DB.issuer("opted_out_at", "t_a", "CON-1")[0][0]
        self.assertEqual(self.status("unsubscribe", ref), "used")
        self.assertGreater(DB.issuer("opted_out_at", "t_a", "CON-1")[0][0], before)


class RefusalTests(PgCase):
    def test_every_refused_link_gets_the_same_answer_and_the_reason_stays_in_the_audit(self):
        refs = {**self.each_kind(), "pay": self.link("t_a", "pay", "INV-1")}
        other = {"unsubscribe": "pay", "accept": "unsubscribe", "accept-document": "pay"}
        for operation, wrong in other.items():
            kind = operation.removesuffix("-document")
            revoked, expired = self.link("t_a", kind, TARGET[kind]), self.link("t_a", kind, TARGET[kind])
            DB.issuer("revoke_link", "u_1", "t_a", revoked)
            DB.admin("UPDATE gateway_public.link SET created_at = now() - interval '2 h', expires_at = now() - "
                     "interval '1 h' WHERE ref = $1", expired)
            empty = {} if kind != "accept" else {"no_document": self.link("t_a", kind, "DOC-9")}
            for reason, bad in {"no_link": "ref_never_made", "other_kind": refs[wrong], "revoked": revoked,
                                "expired": expired, **empty}.items():
                with self.subTest(operation=operation, reason=reason):
                    answer = self.show(bad) if operation == "accept-document" else self.status(operation, bad)
                    self.assertIn(answer, ("unknown", ("unknown", None, None)))
                    row = DB.admin("SELECT * FROM gateway_public.audit ORDER BY id DESC LIMIT 1")[0]
                    self.assertEqual((row["action"], row["status"], row["reason"], row["ref"], row["key_id"]),
                                     (operation, "unknown", reason, bad, "g1"))
                    self.assertEqual(row["tenant_id"], None if reason == "no_link" else "t_a")
        self.assert_nothing_recorded()

    def test_a_used_link_that_is_withdrawn_is_unknown_and_no_longer_used(self):
        refs = self.each_kind()
        for operation in ("unsubscribe", "accept"):
            self.assertEqual(self.status(operation, refs[operation]), "ok")
            DB.issuer("revoke_link", "u_1", "t_a", refs[operation])
            self.assertEqual([self.status(operation, refs[operation], n) for n in (N1, N2)], ["unknown", "unknown"])

    def test_the_callers_own_refusal_is_written_with_the_company_of_the_link(self):
        ref = self.each_kind()["accept"]
        for given, tenant in ((ref, "t_a"), ("ref_never_made", None), (None, None)):
            self.store.note_refusal(self.claimed(), "accept", "bad_request", given)
            row = DB.admin("SELECT * FROM gateway_public.audit ORDER BY id DESC LIMIT 1")[0]
            self.assertEqual((row["status"], row["reason"], row["ref"], row["tenant_id"]),
                             ("refused", "bad_request", given, tenant))

    def test_no_audit_row_means_no_effect_and_no_answer(self):
        refs = self.each_kind()
        DB.admin("""CREATE FUNCTION public.broken() RETURNS trigger LANGUAGE plpgsql AS
                    $$ BEGIN RAISE EXCEPTION 'audit is full'; END $$;
                    CREATE TRIGGER broken BEFORE INSERT ON gateway_public.audit
                    FOR EACH ROW EXECUTE FUNCTION public.broken()""", script=True)
        try:
            for operation, ref in [*refs.items(), ("unsubscribe", "ref_never_made")]:
                with self.assertRaises(PublicLinksUnavailable):
                    self.status(operation, ref)
            with self.assertRaises(PublicLinksUnavailable):
                self.shop()
            with self.assertRaisesRegex(Exception, "audit is full"):
                DB.issuer("revoke_link", "u_1", "t_a", refs["accept"])
        finally:
            DB.admin("DROP TRIGGER broken ON gateway_public.audit; DROP FUNCTION public.broken", script=True)
        self.assert_nothing_recorded()
        self.assertEqual({op: self.status(op, ref) for op, ref in refs.items()}, dict.fromkeys(refs, "ok"))

    def test_a_blocked_store_gives_up_in_time_and_leaves_nothing_behind(self):
        ref = self.each_kind()["accept"]

        async def hold():
            conn = await DB.connect()
            try:
                await conn.execute("BEGIN; SELECT FROM gateway_public.link FOR UPDATE")
                store = self.open(timeout_s=1.0)
                await asyncio.to_thread(self.shop, "shop", store)  # connected before the clock starts
                began = time.monotonic()
                with self.assertRaises(PublicLinksUnavailable):
                    await asyncio.to_thread(self.status, "accept", ref, N1, store)
                return time.monotonic() - began
            finally:
                await conn.close()
        self.assertLess(asyncio.run(hold()), 3)
        self.assertEqual(DB.issuer("acceptances_of", "t_a", "DOC-1"), [])

    def test_the_nonce_is_kept_only_as_a_hash(self):
        refs = self.each_kind()
        for operation, ref in refs.items():
            self.status(operation, ref)
        for table in TABLES:
            self.assertNotIn(N1, repr([tuple(r) for r in DB.admin(f"SELECT * FROM gateway_public.{table}")]))

    def test_a_text_is_published_once_per_version_in_lengths_the_page_shows(self):
        self.document(title="\u200fشروط \U0001f600" + "x" * 292)  # 300 units: the emoji is two
        self.assertEqual(self.show(self.link("t_a", "accept", "DOC-1"))[0], "ok")
        for version, title in (("rev-1", "Another text"), ("rev-2", "x" * 301), ("rev-2", "\U0001f600" * 151),
                               ("rev-2", ""), ("", "x"), ("v" * 129, "x"), ("a\nb", "x"), ("rev-2", "a\x7fb"),
                               ("rev-2", "a\x85b"), ("rev-2", "a\u202eb"), ("rev-2", "a\ufffdb")):
            with self.subTest(version=version[:9], title=title[:9]), self.assertRaises(Exception):
                self.document(version=version, title=title)
        self.assertEqual(DB.one("SELECT count(*) FROM gateway_public.document_revision"), 1)


if __name__ == "__main__":
    unittest.main()
