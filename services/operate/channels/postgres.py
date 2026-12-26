"""The durable stores of the channel ports on PostgreSQL, one database per country region (OPR-015, ADR-0151).

The rules live in SQL functions (`migrations/0001_channels.sql`): each port call is one statement and so one
transaction. This module calls them, with a time limit, and turns every failure into `StoreUnavailable`. No driver text
leaves it: that can carry a row's values. A repeated statement gets the first one's answer, so each is tried twice.

asyncpg is imported on first use, so the package works without it."""
from __future__ import annotations

import asyncio
import logging
import os
import ssl
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .models import Binding, Consent, InboxItem

_LOG = logging.getLogger("seshna.channels")
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_CONNECT_KEYS = {"host", "port", "user", "password", "database", "ssl"}
# A login that can do more than run the functions is a deployment mistake: refuse to work with it.
_TOO_MUCH = """SELECT EXISTS (SELECT FROM pg_roles r WHERE r.rolname IN (current_user, 'channels_runtime')
        AND (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole OR r.rolcreatedb OR r.rolreplication))
    OR EXISTS (SELECT FROM pg_roles r WHERE r.rolname NOT IN (current_user, 'channels_runtime')
        AND pg_has_role(r.oid, 'MEMBER'))
    OR EXISTS (SELECT FROM pg_class c WHERE c.relnamespace = 'channels'::regnamespace AND c.relkind = 'r'
        AND has_any_column_privilege(c.oid, 'SELECT, INSERT, UPDATE, REFERENCES'))
    OR EXISTS (SELECT FROM pg_class c WHERE c.relnamespace = 'channels'::regnamespace AND c.relkind = 'r'
        AND has_table_privilege(c.oid, 'DELETE, TRUNCATE, TRIGGER'))"""


class StoreUnavailable(Exception):
    """The store did not answer, or refused. Says nothing else on purpose."""


class ChannelDatabase:
    """A few connections on a private event loop, so the synchronous ports get a hard time limit and any thread may
    call. `connect_args` returns host, port, user, password, database and ssl; it is asked per connection, so a rotated
    password is picked up. A call takes at most `2 * attempt_seconds`, inside the two seconds the ports allow."""

    def __init__(self, *, region: str, connect_args: Callable[[], Mapping[str, Any]], attempt_seconds: float = 0.9,
                 connections: int = 8) -> None:
        self.region, self._connect_args = region, connect_args
        self._attempt, self._size = attempt_seconds, connections
        self._lock, self._loop, self._pid, self._pool = threading.Lock(), None, 0, None
        self._closed = False

    def call(self, name: str, sql: str, *args) -> list:
        with self._lock:
            if self._closed or (self._loop is not None and self._pid != os.getpid()):
                raise StoreUnavailable("closed, or opened before a fork")
            if self._loop is None:
                self._loop, self._pid = asyncio.new_event_loop(), os.getpid()
                threading.Thread(target=self._loop.run_forever, name="channel-store", daemon=True).start()
        end = time.monotonic() + 2 * self._attempt
        for _ in range(2):
            limit = min(self._attempt, end - time.monotonic())
            if limit <= 0:
                break
            future = asyncio.run_coroutine_threadsafe(self._once(sql, args, limit), self._loop)
            try:
                return future.result(limit + 0.1)  # the loop's own limit comes first
            except Exception as e:  # name and code only
                future.cancel()
                _LOG.warning("channel store call failed: call=%s error=%s/%s", name, type(e).__name__,
                             getattr(e, "sqlstate", None))
        raise StoreUnavailable(name)

    async def _once(self, sql, args, limit):
        async with asyncio.timeout(limit):
            pool = self._pool
            if pool is None:
                import asyncpg

                pool = self._pool = await asyncpg.create_pool(min_size=0, max_size=self._size, connect=self._connect)
            conn = await pool.acquire()
            try:
                return await conn.fetch(sql, *args)
            except BaseException:
                conn.terminate()  # its state is unknown, and waiting for it to settle could outlast the limit
                raise
            finally:
                await pool.release(conn)

    async def _connect(self, *_, **pool):
        """`pool` holds the loop and the classes that asyncpg's pool needs; everything else is explicit, so that no
        environment variable or password file can point the store elsewhere."""
        import asyncpg

        given = {"port": 5432, "ssl": False, **await asyncio.to_thread(self._connect_args)}
        if set(given) != _CONNECT_KEYS or not all(given[k] for k in ("host", "user", "password", "database")):
            raise ValueError("connection settings")
        tls = given["ssl"]
        if given["host"] not in _LOOPBACK and not (isinstance(tls, ssl.SSLContext) and tls.check_hostname
                                                   and tls.verify_mode == ssl.CERT_REQUIRED):
            raise ValueError("a remote store needs TLS with a verified server name")
        wait = str(max(1, int(self._attempt * 900)))  # below our own limit, so that the server gives up first
        conn = await asyncpg.connect(**given, **pool, server_settings={
            "application_name": "channels", "statement_timeout": wait, "lock_timeout": wait,
            "synchronous_commit": "on", "default_transaction_isolation": "read committed"})
        try:
            if await conn.fetchval(_TOO_MUCH) is not False:
                raise StoreUnavailable("the login may do more than run the functions")
            if await conn.fetchval("SELECT channels.region()") != self.region:
                raise StoreUnavailable("another region's database")
        except BaseException:
            conn.terminate()
            raise
        return conn

    def close(self) -> None:
        with self._lock:
            if not self._closed and self._loop is not None and self._pid == os.getpid():
                self._loop.call_soon_threadsafe(lambda: (self._pool and self._pool.terminate(), self._loop.stop()))
            self._closed = True


class _Store:
    """Every call names one company, and a company whose data belongs in another region is refused before its ids are
    sent. `tenant_region` is the company registry's lookup, never a value from a request."""

    def __init__(self, db: ChannelDatabase, tenant_region: Callable[[str], str | None], vault, clock) -> None:
        self._db, self._region_of, self._vault, self._clock = db, tenant_region, vault, clock

    def _rows(self, function: str, tenant_id: str, *args, select: str = "*") -> list:
        try:
            region = self._region_of(tenant_id)
        except Exception:
            region = None
        if region != self._db.region:
            raise StoreUnavailable("the company does not belong to this region")
        marks = ", ".join(f"${i + 1}" for i in range(len(args) + 1))
        return self._db.call(function, f"SELECT {select} FROM channels.{function}({marks}) AS x", tenant_id, *args)

    def _one(self, function: str, tenant_id: str, *args, **kw):
        rows = self._rows(function, tenant_id, *args, **kw)
        return rows[0] if rows else None


class PostgresConsents(_Store):
    def latest(self, tenant_id, user_id, channel, purpose):
        r = self._one("latest_consent", tenant_id, user_id, channel, purpose)
        return None if r is None else Consent(r["consent_id"], r["tenant_id"], r["user_id"], r["channel"], r["purpose"],
                                              r["granted_at"], r["revoked_at"], r["granted_by"], r["text_version"],
                                              r["language"])


class PostgresBindings(_Store):
    def get(self, tenant_id, user_id, channel):
        r = self._one("binding_of", tenant_id, user_id, channel)
        if r is None or r["ended_at"] is not None:
            return None
        address = self._vault.open(bytes(r["address_sealed"]), tenant_id, user_id, channel)
        return Binding(r["tenant_id"], r["user_id"], r["channel"], address, r["verified_at"], True,
                       r["member_version"], frozenset(r["roles"]))


class PostgresSettings(_Store):
    def whatsapp_cleared(self, tenant_id):
        return self._one("settings_of", tenant_id)["whatsapp_cleared"] is True

    def push_enabled(self, tenant_id):
        return self._one("settings_of", tenant_id)["push_enabled"] is True


class PostgresClaims(_Store):
    def is_claimed(self, tenant_id, event_id, user_id, channel):
        return self._one("is_claimed", tenant_id, event_id, user_id, channel)[0]

    def claim(self, tenant_id, event_id, user_id, channel, attempt_id):
        return self._one("claim_event", tenant_id, event_id, user_id, channel, attempt_id, self._clock())[0]

    def release(self, tenant_id, event_id, user_id, channel, attempt_id):
        self._one("release_claim", tenant_id, event_id, user_id, channel, attempt_id, self._clock())


class PostgresBudget(_Store):
    """The period is the calendar month in UTC (placeholder until the founders name one)."""

    def _period(self) -> str:
        return datetime.fromtimestamp(self._clock(), timezone.utc).strftime("%Y-%m")

    def reserve(self, tenant_id, attempt_id, units, user_id, person_percent):
        answer = self._one("budget_reserve", tenant_id, attempt_id, units, self._period(), user_id, person_percent)[0]
        return {"ok": True, "person": "person"}.get(answer, False)

    def charge(self, tenant_id, attempt_id, units):
        self._one("budget_charge", tenant_id, attempt_id, units)

    def release(self, tenant_id, attempt_id):
        self._one("budget_release", tenant_id, attempt_id, self._period())


class PostgresSendGuards:
    def __init__(self, db: ChannelDatabase) -> None:
        self._db = db

    def push_hosts(self):
        return [r[0] for r in self._db.call("push_hosts", "SELECT channels.push_hosts()")]

    def send_seconds(self, channel):
        return self._db.call("send_seconds", "SELECT channels.send_seconds($1)", channel)[0][0]


class PostgresOptIns(_Store):
    def start(self, person, opt_in_id, channel, text_version, language, *, keep):
        self._one("opt_in_start", person.tenant_id, person.user_id, opt_in_id, channel, text_version, language,
                  self._clock(), keep)

    def set_code(self, person, opt_in_id, channel, phone, code, *, valid, offer_age, per_person, per_number):
        now, v = self._clock(), self._vault
        return self._one("opt_in_code", person.tenant_id, person.user_id, opt_in_id,
                         v.seal(phone, person.tenant_id, person.user_id, channel), v.lookup(channel, phone),
                         v.code(opt_in_id, code), now, now + valid, now - offer_age, per_person, per_number)[0]

    def is_open(self, person, opt_in_id):
        return self._one("opt_in_open", person.tenant_id, person.user_id, opt_in_id)[0]

    def unsent(self, person, opt_in_id):
        self._one("opt_in_unsent", person.tenant_id, person.user_id, opt_in_id, self._clock())

    def confirm(self, person, opt_in_id, code, consent_id, purpose, *, tries):
        return self._one("opt_in_confirm", person.tenant_id, person.user_id, opt_in_id,
                         self._vault.code(opt_in_id, code), consent_id, purpose, person.member_version,
                         sorted(person.roles), self._clock(), tries)[0]

    def holder(self, person, opt_in_id):
        r = self._one("number_holder", person.tenant_id, person.user_id, opt_in_id)
        return None if r is None else (r["tenant_id"], r["user_id"])

    def close(self, tenant_id, user_id, channel, reason):
        self._one("close_links", tenant_id, user_id, channel, reason, self._clock())

    def stop(self, channel, phone):
        rows = self._db.call("number_stop", "SELECT * FROM channels.number_stop($1, $2, $3)", channel,
                             self._vault.lookup(channel, phone), self._clock())
        return [(r["tenant_id"], r["user_id"]) for r in rows]

    def start_again(self, channel, phone, sent_at):
        self._db.call("number_start", "SELECT channels.number_start($1, $2, $3)", channel,
                      self._vault.lookup(channel, phone), sent_at)

    def sweep(self, *, opt_in_age, link_kept, link_age):
        now = self._clock()
        rows = self._db.call("sweep", "SELECT * FROM channels.sweep($1, $2, $3, $4)", now, now - opt_in_age,
                             now - link_kept, now - link_age)
        return [(r["tenant_id"], r["user_id"], r["channel"]) for r in rows]


class PostgresInbox(_Store):
    def put(self, tenant_id, user_id, event_id, kind, count, link_hash, valid):
        now = self._clock()
        self._one("inbox_put", tenant_id, user_id, event_id, kind, count, link_hash, now, now + valid)

    def unlink(self, tenant_id, user_id, link_hash):
        self._one("inbox_unlink", tenant_id, user_id, link_hash)

    def items(self, person, limit):
        return [_item(r) for r in self._rows("inbox_items", person.tenant_id, person.user_id, limit)]

    def open(self, person, link_hash):
        r = self._one("link_open", person.tenant_id, person.user_id, link_hash, str(uuid.uuid4()), self._clock(),
                      select="x.status, (x.item).*")
        return r["status"], _item(r) if r["status"] == "ok" else None


def _item(r) -> InboxItem:
    return InboxItem(r["event_id"], r["kind"], r["count"], r["created_at"], r["opened_at"])


@dataclass(frozen=True)
class ChannelStores:
    """One region's stores, by the name of the port each one stands behind."""
    consent: Any
    bindings: Any
    settings: Any
    claims: Any
    spend: Any
    guards: Any
    opt_ins: Any
    inbox: Any


def postgres_stores(db: ChannelDatabase, *, tenant_region, vault, clock=time.time) -> ChannelStores:
    a = (db, tenant_region, vault, clock)
    return ChannelStores(PostgresConsents(*a), PostgresBindings(*a), PostgresSettings(*a), PostgresClaims(*a),
                         PostgresBudget(*a), PostgresSendGuards(db), PostgresOptIns(*a), PostgresInbox(*a))
