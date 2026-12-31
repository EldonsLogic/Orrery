"""WEB-061: the store of the public links on PostgreSQL, through the store's own login.

The server comes from PUBLIC_LINKS_PG_PORT and PUBLIC_LINKS_PG_PASSWORD (its `postgres` administrator, on 127.0.0.1).
Use an empty, disposable one: databases and roles are made on it. Without one the tests are skipped; REQUIRE_PG_TESTS=1
(.github/workflows/public-port.yml) makes that an error."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import logging
import os
from pathlib import Path
import re
import secrets
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gateway.public_links import PostgresLinkStore, PublicLinksUnavailable  # noqa: E402
from gateway.public_links.store import FUNCTIONS  # noqa: E402

MIGRATIONS = sorted((Path(__file__).resolve().parents[1] / "public_links" / "migrations").glob("0*.sql"))
TABLES = ("store_region", "link", "issued", "document_revision", "document", "acceptance", "opt_out", "pay_session",
          "storefront", "seen_request", "audit", "removed_link")
LAST_AUDIT = "SELECT * FROM gateway_public.audit ORDER BY id DESC LIMIT 1"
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
        for migration in MIGRATIONS:
            self.admin(migration.read_text(encoding="utf-8"), script=True)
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
        self.empty()
        self.store = self.open()
        self.numbers: dict[str, str] = {}  # the link number each ref was issued with

    def empty(self) -> None:
        DB.admin("SET session_replication_role = replica; TRUNCATE "
                 + ", ".join(f"gateway_public.{t}" for t in TABLES if t != "store_region"), script=True)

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
        row = (store or self.store).accept_document(self.claimed(store), ref)
        return row["status"], row["title"], row["version"]

    def shop(self, slug="shop", store=None) -> str:
        return (store or self.store).storefront(self.claimed(store), slug)

    def status(self, operation, ref, nonce=None, store=None, **more) -> str:
        nonce = nonce or self.numbers.get(ref, N1)
        if operation == "accept-document":
            return self.show(ref, store)[0]
        if operation == "accept":
            more = {"page_at": AT, "version": "rev-1", "locale": "ar", "link_kid": "a1", **more}
        return getattr(store or self.store, operation)(self.claimed(store), ref, nonce, **more)

    def link(self, tenant, kind, target, life=timedelta(days=1)) -> str:
        end = None if kind == "unsubscribe" else datetime.now(timezone.utc) + life
        ref, nonce = DB.issuer("issue_link", "u_1", tenant, kind, target, end)[0]
        self.numbers[ref] = nonce
        return ref

    def also_issued(self, ref, *nonces) -> None:
        """More links with the same ref, which the port contract allows and `issue_link` never makes."""
        for nonce in nonces:
            DB.admin("INSERT INTO gateway_public.issued VALUES ($1, $2)", ref, hashlib.sha256(nonce.encode()).digest())

    def document(self, tenant="t_a", document="DOC-1", version="rev-1", title="Synthetic terms") -> None:
        DB.issuer("publish_document", "u_1", tenant, document, version, title)

    def withdraw(self, ref) -> None:
        """As the owner of the tables, for a link of any kind; the company side cannot withdraw an unsubscribe link."""
        DB.admin("UPDATE gateway_public.link SET revoked_at = now() WHERE ref = $1", ref)

    def each_kind(self, tenant="t_a") -> dict[str, str]:
        self.document(tenant)
        return {operation: self.link(tenant, kind, TARGET[kind])
                for operation, kind in (("unsubscribe",) * 2, ("accept",) * 2, ("accept-document", "accept"))}

    def assert_nothing_recorded(self) -> None:
        counts = "SELECT (SELECT count(*) FROM gateway_public.acceptance) + (SELECT count(*) FROM gateway_public.opt_out)"
        self.assertEqual(DB.one(counts), 0)

    def at_once(self, calls, held="SELECT FROM gateway_public.link FOR UPDATE") -> list:
        """Runs the calls, each on a store of its own, and lets none pass `held` until all of them wait for it."""
        stores = [self.open() for _ in calls]

        async def hold():
            conn = await DB.connect()
            try:
                await conn.execute(f"BEGIN; {held}")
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
                logging.disable(logging.NOTSET)
                with self.assertLogs("gateway.public_links.store", "WARNING") as log, \
                        self.assertRaises(PublicLinksUnavailable):
                    self.status("unsubscribe", ref, store=self.open())
                self.assertEqual([r.getMessage() for r in log.records], [
                    "public link store call failed: call=claim_request error=LoginHasTooManyRights/None"])
            finally:
                DB.admin(take, script=True)
        self.assertEqual(self.status("unsubscribe", ref, store=self.open()), "ok")

    def test_the_way_back_to_the_code_of_0001_and_forward_again(self):
        """As the head of 0002 says it. The code of 0001 knew six functions and refuses a login that may run more."""
        head = MIGRATIONS[1].read_text(encoding="utf-8").split("BEGIN;")[0]
        back = " ".join(re.search(r"(REVOKE EXECUTE .*?);", head.replace("--", ""), re.DOTALL)[1].split())
        forward = back.replace("REVOKE", "GRANT").replace("FROM", "TO")
        ref, known = self.each_kind()["unsubscribe"], ("claim_request", "note_refusal", "unsubscribe", "accept_document",
                                                       "accept", "storefront_of")
        number = hashlib.sha256(self.numbers[ref].encode()).digest()
        with mock.patch("gateway.public_links.store.FUNCTIONS", known):
            with self.assertRaises(PublicLinksUnavailable):
                self.open().claim_request(secrets.token_urlsafe(16), "g1")
            DB.admin(back, script=True)
            try:
                old = self.open()
                self.assertEqual(old._call("unsubscribe", self.claimed(old), ref, number)["unsubscribe"], "ok")
            finally:
                DB.admin(forward, script=True)
        self.assertEqual(self.status("unsubscribe", ref, store=self.open()), "used")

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
        self.assertIs(DB.issuer("revoke_link", "u_1", "t_b", a["accept"])[0][0], False)
        self.assertEqual(self.status("accept", a["accept"]), "ok")
        self.assertIs(DB.issuer("revoke_link", "u_1", "t_a", a["accept"])[0][0], True)
        self.assertEqual([self.status("accept", r["accept"]) for r in (a, b)], ["unknown", "ok"])

    def test_an_unsubscribe_link_cannot_be_withdrawn_by_the_company(self):
        ref = self.each_kind()["unsubscribe"]
        for tenant, status in (("t_a", "refused"), ("t_b", "unknown")):  # another company learns nothing of the link
            self.assertIs(DB.issuer("revoke_link", "u_1", tenant, ref)[0][0], False)
            row = DB.admin(LAST_AUDIT)[0]
            self.assertEqual((row["action"], row["status"], row["actor"], row["tenant_id"], row["ref"]),
                             ("revoke-link", status, "u_1", tenant, ref))
        self.assertEqual(self.status("unsubscribe", ref), "ok")
        self.assertIsNotNone(DB.issuer("opted_out_at", "t_a", "CON-1")[0][0])

    def test_a_shop_address_belongs_to_one_company_also_after_it_is_taken_down(self):
        def put(tenant, live):
            return DB.issuer("set_storefront", "u_1", tenant, "shop", live)[0][0], self.shop()
        self.assertEqual(self.shop(), "unknown")
        self.assertEqual([put("t_a", True), put("t_b", False), put("t_a", False), put("t_b", True)],
                         [(True, "ok"), (False, "ok"), (True, "unknown"), (False, "unknown")])

    def test_a_record_cannot_name_another_company_than_its_link(self):
        ref = self.each_kind("t_a")["unsubscribe"]
        with self.assertRaisesRegex(Exception, "opt_out_ref_tenant_id_contact_id_fkey"):
            DB.admin("INSERT INTO gateway_public.opt_out VALUES ($1, $2, 't_b', 'CON-1', now(), now())", ref,
                     hashlib.sha256(self.numbers[ref].encode()).digest())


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
            self.store.unsubscribe(secrets.token_urlsafe(16), ref, self.numbers[ref])
        self.assertEqual(DB.one("SELECT count(*) FROM gateway_public.opt_out"), 0)

    def test_single_use_is_keyed_on_ref_and_nonce_and_an_acceptance_starts_things_once_per_version(self):
        first = self.each_kind()["accept"]
        second = self.link("t_a", "accept", "DOC-1")
        self.also_issued(first, N1, N2, "nonceCCCCCC3")
        self.assertEqual(self.status("accept", second), "ok")
        got = self.at_once([lambda store, n=n: self.status("accept", first, n, store) for n in (N1, N2)])
        self.assertEqual(got, ["ok", "ok"])
        self.document(version="rev-2")
        self.assertEqual(self.status("accept", first, "nonceCCCCCC3", version="rev-2", locale="en", link_kid=None),
                         "ok")
        rows = [r for r in DB.issuer("acceptances_of", "t_a", "DOC-1") if r["ref"] == first]
        self.assertEqual([r["version"] for r in rows], ["rev-1", "rev-1", "rev-2"])
        self.assertEqual([r["starts"] for r in rows], [False, False, True])  # the second link has the start of rev-1
        self.assertEqual([(r["locale"], r["link_kid"]) for r in rows], [("ar", "a1"), ("ar", "a1"), ("en", None)])
        self.assertEqual({r["page_at"] for r in rows}, {AT})
        self.assertLess(rows[0]["at"], datetime.now(timezone.utc) + timedelta(hours=1))

    def test_two_links_for_one_document_accepted_at_the_same_moment_start_things_once(self):
        """Eldon on Q-844: every acceptance is kept, and what an acceptance starts runs once per document version."""
        self.document()
        self.document("t_b")
        links = [self.link("t_a", "accept", "DOC-1") for _ in range(2)]
        # Both have decided whether they are the first before either row is there, unless one waits for the other.
        DB.admin("""CREATE FUNCTION public.slow() RETURNS trigger LANGUAGE plpgsql AS
                    $$ BEGIN PERFORM pg_sleep(0.3); RETURN NEW; END $$;
                    CREATE TRIGGER slow BEFORE INSERT ON gateway_public.acceptance
                    FOR EACH ROW EXECUTE FUNCTION public.slow()""", script=True)
        try:
            for held in ("link", "document"):
                with self.subTest(held=held):
                    DB.admin("SET session_replication_role = replica; TRUNCATE gateway_public.acceptance", script=True)
                    got = self.at_once([lambda store, r=r: self.status("accept", r, store=store) for r in links],
                                       f"SELECT FROM gateway_public.{held} FOR UPDATE")
                    self.assertEqual(got, ["ok", "ok"])
                    rows = DB.issuer("acceptances_of", "t_a", "DOC-1")
                    self.assertEqual({r["ref"] for r in rows}, set(links))
                    self.assertEqual(sorted(r["starts"] for r in rows), [False, True])
        finally:
            DB.admin("DROP TRIGGER slow ON gateway_public.acceptance; DROP FUNCTION public.slow", script=True)
        DB.issuer("revoke_link", "u_1", "t_a", links[0])
        self.assertEqual(self.status("accept", self.link("t_a", "accept", "DOC-1")), "ok")
        self.assertEqual([r["starts"] for r in DB.issuer("acceptances_of", "t_a", "DOC-1")].count(True), 1)
        self.assertEqual(self.status("accept", self.link("t_b", "accept", "DOC-1")), "ok")  # another company's own
        self.assertEqual([r["starts"] for r in DB.issuer("acceptances_of", "t_b", "DOC-1")], [True])

    def test_an_acceptance_waits_for_a_new_version_that_is_being_published(self):
        ref = self.each_kind()["accept"]
        publish = "SELECT gateway_public.publish_document('r1', 'u_1', 't_a', 'DOC-1', 'rev-2', 'New terms')"
        self.assertEqual(self.at_once([lambda store: self.status("accept", ref, store=store)], publish), ["stale"])
        self.assertEqual(DB.issuer("acceptances_of", "t_a", "DOC-1"), [])

    def test_a_request_id_serves_one_operation_on_one_link(self):
        refs, rid = self.each_kind(), self.claimed()
        self.assertEqual(self.store.accept_document(rid, refs["accept"])["status"], "ok")
        for call in (lambda: self.store.accept_document(rid, self.link("t_a", "accept", "DOC-1")),
                     lambda: self.store.unsubscribe(rid, refs["unsubscribe"], self.numbers[refs["unsubscribe"]]),
                     lambda: self.store.storefront(rid, "shop")):
            with self.assertRaises(PublicLinksUnavailable):
                call()
        self.assert_nothing_recorded()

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


class IssuedTests(PgCase):
    """ADR-0189, Eldon's choice (b): the gateway checks a link against its own list of issued links."""

    def test_a_link_number_that_was_not_issued_for_this_link_is_refused(self):
        refs = self.each_kind()
        others = {op: self.link("t_a", op, TARGET[op]) for op in ("unsubscribe", "accept")}  # same contact and document
        for operation in ("unsubscribe", "accept"):
            ref, crossed = refs[operation], "accept" if operation == "unsubscribe" else "unsubscribe"
            wrong = {"never issued": N1, "of another link": self.numbers[others[operation]],
                     "of another purpose": self.numbers[refs[crossed]]}
            for name, nonce in wrong.items():
                with self.subTest(operation=operation, number=name):
                    self.assertEqual(self.status(operation, ref, nonce), "not_issued")
                    row = DB.admin(LAST_AUDIT)[0]
                    self.assertEqual((row["status"], row["reason"], row["ref"], row["tenant_id"], row["nonce_hash"]),
                                     ("unknown", "not_issued", ref, "t_a", hashlib.sha256(nonce.encode()).digest()))
        self.assert_nothing_recorded()
        self.assertEqual({op: self.status(op, ref) for op, ref in refs.items()}, dict.fromkeys(refs, "ok"))

    def test_five_guesses_and_the_real_number_at_once_record_the_real_one_only(self):
        ref = self.each_kind()["accept"]
        numbers = [f"nonceGUESS0{n}" for n in range(5)] + [self.numbers[ref]]
        got = self.at_once([lambda store, n=n: self.status("accept", ref, n, store) for n in numbers])
        self.assertEqual(got, ["not_issued"] * 5 + ["ok"])
        self.assertEqual(len(DB.issuer("acceptances_of", "t_a", "DOC-1")), 1)

    def test_the_database_itself_refuses_a_record_for_a_number_that_was_not_issued(self):
        refs = self.each_kind()
        for table, sql in (
                ("opt_out", "INSERT INTO gateway_public.opt_out VALUES ($1, $2, 't_a', 'CON-1', now(), now())"),
                ("acceptance", "INSERT INTO gateway_public.acceptance VALUES ($1, $2, 't_a', 'DOC-1', 'rev-1', 'ar', "
                               "NULL, now(), now(), true)")):
            with self.assertRaisesRegex(Exception, f"{table}_ref_nonce_hash_fkey"):
                DB.admin(sql, refs["unsubscribe" if table == "opt_out" else "accept"], bytes(32))

    def test_a_link_number_fits_the_page_and_is_new_every_time(self):
        self.each_kind()
        self.each_kind("t_b")
        self.assertEqual(len(set(self.numbers.values())), len(self.numbers))
        for ref, nonce in self.numbers.items():
            self.assertRegex(ref, r"\A[A-Za-z0-9_-]{43}\Z")
            self.assertRegex(nonce, r"\A[A-Za-z0-9_-]{12}\Z")

    def test_an_unsubscribe_link_outlives_the_pages_ten_years_and_no_one_can_shorten_it(self):
        ref = self.link("t_a", "unsubscribe", "CON-1")
        self.assertGreater(DB.one("SELECT expires_at - now() FROM gateway_public.link WHERE ref = $1", ref),
                           timedelta(days=3650))
        soon = datetime.now(timezone.utc) + timedelta(seconds=1)
        for kind, end in (("unsubscribe", soon), ("pay", None), ("accept", None)):
            with self.subTest(kind=kind), self.assertRaisesRegex(Exception, "bad life"):
                DB.issuer("issue_link", "u_1", "t_a", kind, TARGET[kind], end)


class AuditTests(PgCase):
    def test_a_row_names_the_text_or_the_shop_address_that_was_changed_or_asked_for(self):
        def last() -> tuple:
            row = DB.admin(LAST_AUDIT)[0]
            return tuple(row[c] for c in ("action", "status", "actor", "tenant_id", "subject", "version", "live"))
        self.document(version="rev-7")
        self.assertEqual(last(), ("publish-document", "ok", "u_1", "t_a", "DOC-1", "rev-7", None))
        for tenant, live, status in (("t_a", True, "ok"), ("t_b", True, "refused"), ("t_a", False, "ok")):
            DB.issuer("set_storefront", "u_2", tenant, "shop", live)
            self.assertEqual(last(), ("set-storefront", status, "u_2", tenant, "shop", None, live))
        self.shop("shop")
        self.assertEqual(last(), ("storefront", "unknown", None, None, "shop", None, None))

    def test_the_public_side_cannot_write_the_words_of_the_company_side(self):
        for action in ("issue-link", "revoke-link", "publish-document", "set-storefront", "claim"):
            with self.subTest(action=action), self.assertRaises(PublicLinksUnavailable):
                self.store.note_refusal(self.claimed(), action, "bad_request")
        self.assertEqual(DB.one("SELECT count(*) FROM gateway_public.audit"), 0)
        for action in ("pay-start", "unsubscribe", "accept-document", "accept", "storefront", "other"):
            self.store.note_refusal(self.claimed(), action, "bad_request")
            self.assertEqual(DB.admin(LAST_AUDIT)[0]["action"], action)

    def test_nothing_of_a_wrong_shape_or_length_gets_into_a_row(self):
        for call in (lambda: self.store.note_refusal(self.claimed(), "accept", "bad_request", "r" * 100_000),
                     lambda: self.store.note_refusal(self.claimed(), "accept", "bad_request", "ref with a space"),
                     lambda: self.store.note_refusal(self.claimed(), "a synthetic name and number", "bad_request"),
                     lambda: self.store.note_refusal(self.claimed(), "accept", "a synthetic name and number"),
                     lambda: self.show("r" * 65), lambda: self.shop("s" * 65), lambda: self.shop("a shop")):
            with self.assertRaises(PublicLinksUnavailable):
                call()
        for column, actor, tenant, ref in (
                ("ref", "u_1", "t_a", "r" * 65), ("actor", "u" * 65, "t_a", "ref_never_made"),
                ("actor", "", "t_a", "ref_never_made"), ("actor", "A Name\n+000 synthetic", "t_a", "ref_never_made"),
                ("actor", "u_1\n", "t_a", "ref_never_made"), ("tenant_id", "u_1", "t" * 65, "ref_never_made"),
                ("tenant_id", "u_1", "a company", "ref_never_made")):
            with self.subTest(column=column), self.assertRaisesRegex(Exception, f"audit_{column}_check"):
                DB.issuer("revoke_link", actor, tenant, ref)
        for size in (0, 31, 33, 100_000):  # the store sends a SHA-256; only the login itself can send anything else
            with self.subTest(size=size), self.assertRaisesRegex(Exception, "audit_nonce_hash_check"):
                DB.admin("SELECT gateway_public.unsubscribe('r1', $1, 'ref_never_made', $2)", self.claimed(), bytes(size),
                         role="runtime")
        with self.assertRaisesRegex(Exception, "seen_request_key_id_check"):  # also when the id was seen before
            DB.admin("SELECT gateway_public.claim_request('r1', $1, $2)", self.claimed(), "k" * 17, role="runtime")
        for column, status, version in (("status", "a synthetic name", None), ("version", "ok", "v" * 129)):
            with self.subTest(column=column), self.assertRaisesRegex(Exception, f"audit_{column}_check"):
                DB.admin("INSERT INTO gateway_public.audit (action, actor, status, version) VALUES ('accept', 'u_1', "
                         "$1, $2)", status, version)
        self.assertEqual(DB.one("SELECT count(*) FROM gateway_public.audit"), 0)


class RefusalTests(PgCase):
    def test_every_refused_link_gets_the_same_answer_and_the_reason_stays_in_the_audit(self):
        refs = {**self.each_kind(), "pay": self.link("t_a", "pay", "INV-1")}
        other = {"unsubscribe": "pay", "accept": "unsubscribe", "accept-document": "pay"}
        for operation, wrong in other.items():
            kind = operation.removesuffix("-document")
            revoked, expired = self.link("t_a", kind, TARGET[kind]), self.link("t_a", kind, TARGET[kind])
            self.withdraw(revoked)
            DB.admin("UPDATE gateway_public.link SET created_at = now() - interval '2 h', expires_at = now() - "
                     "interval '1 h' WHERE ref = $1", expired)
            empty = {} if kind != "accept" else {"no_document": self.link("t_a", kind, "DOC-9")}
            for reason, bad in {"no_link": "ref_never_made", "other_kind": refs[wrong], "revoked": revoked,
                                "expired": expired, **empty}.items():
                with self.subTest(operation=operation, reason=reason):
                    answer = self.show(bad) if operation == "accept-document" else self.status(operation, bad)
                    status = reason if reason in ("no_link", "other_kind") else "unknown"  # only the adapter hears of these
                    self.assertIn(answer, (status, (status, None, None)))
                    row = DB.admin(LAST_AUDIT)[0]
                    self.assertEqual((row["action"], row["status"], row["reason"], row["ref"], row["key_id"]),
                                     (operation, "unknown", reason, bad, "g1"))
                    self.assertEqual(row["tenant_id"], None if reason == "no_link" else "t_a")
        self.assert_nothing_recorded()

    def test_a_used_link_that_is_withdrawn_is_unknown_and_no_longer_used(self):
        refs = self.each_kind()
        for operation in ("unsubscribe", "accept"):
            self.assertEqual(self.status(operation, refs[operation]), "ok")
            self.withdraw(refs[operation])
            self.assertEqual([self.status(operation, refs[operation], n) for n in (None, N2)], ["unknown", "not_issued"])

    def test_the_callers_own_refusal_is_written_with_the_company_of_the_link(self):
        ref = self.each_kind()["accept"]
        for given, tenant in ((ref, "t_a"), ("ref_never_made", None), (None, None)):
            self.store.note_refusal(self.claimed(), "accept", "bad_request", given)
            row = DB.admin(LAST_AUDIT)[0]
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
                    await asyncio.to_thread(self.status, "accept", ref, None, store)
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
            rows = repr([tuple(r) for r in DB.admin(f"SELECT * FROM gateway_public.{table}")])
            self.assertEqual([n for n in self.numbers.values() if n in rows], [])

    def test_a_text_is_published_once_per_version_in_lengths_the_page_shows(self):
        self.document(title="\u200fشروط \U0001f600" + "x" * 292)  # 300 units: the emoji is two
        self.assertEqual(self.show(self.link("t_a", "accept", "DOC-1"))[0], "ok")
        for version, title in (("rev-1", "Another text"), ("rev-2", "x" * 301), ("rev-2", "\U0001f600" * 151),
                               ("rev-2", ""), ("", "x"), ("v" * 129, "x"), ("a\nb", "x"), ("rev-2", "a\x7fb"),
                               ("rev-2", "a\x85b"), ("rev-2", "a\u202eb"),
                               ("rev-2", "a\u2066b"), ("rev-2", "a\u2069b"), ("rev-2", "a\ufffdb")):
            with self.subTest(version=version[:9], title=title[:9]), self.assertRaises(Exception):
                self.document(version=version, title=title)
        self.assertEqual(DB.one("SELECT count(*) FROM gateway_public.document_revision"), 1)


if __name__ == "__main__":
    unittest.main()
