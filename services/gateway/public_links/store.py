"""The PostgreSQL store of the public links (WEB-061). The rules live in `migrations/`: each call here is one statement
and so one transaction, with its audit row in it. Every failure is `PublicLinksUnavailable`; no driver text leaves this
module, it can carry a row's values.

Nothing is tried twice: a call whose answer was lost may have taken effect, and only the visitor's next try can tell.
asyncpg is imported on first use, so the gateway package works without it.
"""
from __future__ import annotations

import asyncio
from datetime import datetime
import hashlib
import logging
import os
import ssl
import threading
from typing import Any, Callable, Mapping

_log = logging.getLogger(__name__)
_CONNECT_KEYS = {"host", "port", "user", "password", "database", "ssl"}
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
FUNCTIONS = ("claim_request", "note_refusal", "pay_begin", "pay_finish", "pay_failed", "pay_told", "unsubscribe",
             "accept_document", "accept", "storefront_of", "refusal_of")
# A login that can do more than run these functions is a deployment mistake: refuse to work with it. It may be a member
# of gateway_public_runtime only, and neither of the two, nor PUBLIC, may own or be granted anything on a table, column
# or sequence of the schema (the check of budget_postgres.py). Rights in other schemas are not looked at.
_TOO_MUCH = """WITH mine AS (SELECT oid FROM pg_roles WHERE rolname IN (current_user, 'gateway_public_runtime')
                           UNION ALL SELECT 0::oid)  -- 0 is PUBLIC
    SELECT EXISTS (SELECT FROM pg_roles r WHERE r.oid IN (SELECT oid FROM mine)
            AND (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole OR r.rolcreatedb OR r.rolreplication))
        OR EXISTS (SELECT FROM pg_roles r WHERE r.oid NOT IN (SELECT oid FROM mine) AND pg_has_role(r.oid, 'MEMBER'))
        OR has_schema_privilege('gateway_public', 'CREATE')
        OR EXISTS (SELECT FROM pg_class c WHERE c.relnamespace = 'gateway_public'::regnamespace AND (
            c.relowner IN (SELECT oid FROM mine)
            OR EXISTS (SELECT FROM aclexplode(c.relacl) a WHERE a.grantee IN (SELECT oid FROM mine))
            OR EXISTS (SELECT FROM pg_attribute t, aclexplode(t.attacl) a
                       WHERE t.attrelid = c.oid AND a.grantee IN (SELECT oid FROM mine))))
        OR EXISTS (SELECT FROM pg_proc p WHERE p.pronamespace = 'gateway_public'::regnamespace
            AND has_function_privilege(p.oid, 'EXECUTE') AND p.proname <> ALL ($1::text[]))"""


class PublicLinksUnavailable(Exception):
    """No answer that can be relied on. The page must show its 503, never `ok` and never `unknown`."""


class LoginHasTooManyRights(Exception):
    """Never leaves this module; its name is in the log line, so the cause can be seen."""


def _hash(nonce: str) -> bytes:
    """The nonce itself never leaves this process."""
    return hashlib.sha256(nonce.encode()).digest()


class PostgresLinkStore:
    """One region's store. `connect_args` returns host, port, user, password, database and ssl; it is asked per
    connection, so a changed password is picked up. A call takes at most `timeout_s`."""

    def __init__(self, *, region: str, connect_args: Callable[[], Mapping[str, Any]], timeout_s: float = 0.8,
                 connections: int = 8) -> None:
        self.region, self.timeout_s = region, timeout_s
        self._connect_args, self._slots = connect_args, asyncio.Semaphore(connections)
        self._idle: list[Any] = []
        self._lock, self._loop, self._pid, self._closed = threading.Lock(), None, 0, False

    def claim_request(self, request_id: str, key_id: str) -> bool:
        """True once per request id. At False the caller must refuse the call. The functions below refuse an id that was
        not claimed, or that already served another operation or link."""
        return self._call("claim_request", request_id, key_id)["claim_request"]

    def note_refusal(self, request_id: str, action: str, reason: str, ref: str | None = None) -> None:
        self._call("note_refusal", request_id, action, reason, ref)

    def pay_begin(self, request_id: str, ref: str, nonce: str) -> Mapping[str, Any]:
        """`status` (`begun` or a refusal of `_use`), `tenant_id`, `invoice_id`, `idempotency_key`."""
        status, row = self._use("pay_begin", request_id, ref, nonce)
        return {**row, "status": status}

    def pay_finish(self, request_id: str, ref: str, nonce: str, key: str, state: str, checkout_id: str | None,
                   expires_at: datetime | None) -> str:
        """`ok`, `used`, `pending`, `expired`, `mismatch` or a refusal of `_use`."""
        return self._use("pay_finish", request_id, ref, nonce, key, state, checkout_id, expires_at)[0]

    def pay_failed(self, request_id: str, ref: str, key: str, reason: str) -> bool:
        """True: tell a person that this checkout is stuck, then call `pay_told`."""
        return self._call("pay_failed", request_id, ref, key, reason)["pay_failed"]

    def pay_told(self, request_id: str, ref: str, key: str) -> None:
        self._call("pay_told", request_id, ref, key)

    def unsubscribe(self, request_id: str, ref: str, nonce: str) -> str:
        """`ok`, `used` or a refusal of `_use`."""
        return self._use("unsubscribe", request_id, ref, nonce)[0]

    def accept_document(self, request_id: str, ref: str) -> Mapping[str, Any]:
        """`status` (`ok` or a refusal of `_use`), `title`, `version`."""
        status, row = self._use("accept_document", request_id, ref)
        return {**row, "status": status}

    def accept(self, request_id: str, ref: str, nonce: str, *, page_at: datetime, version: str, locale: str,
               link_kid: str | None) -> str:
        """`ok`, `used`, `stale` or a refusal of `_use`. `page_at` is the page's clock: kept, never judged."""
        return self._use("accept", request_id, ref, nonce, page_at, version, locale, link_kid)[0]

    def storefront(self, request_id: str, slug: str) -> str:
        """`ok` or `unknown`."""
        return self._call("storefront_of", request_id, slug)["storefront_of"]

    def _use(self, function: str, request_id: str, ref: str, nonce: str | None = None,
             *args: Any) -> tuple[str, Mapping[str, Any]]:
        """A call on a link: its status and its row. A refused link is `not_issued`, `no_link`, `other_kind`, `removed`
        (what they mean: `refusal_of` in 0003) or, for any other reason, `unknown`. The page gets `unknown` for all."""
        number = () if nonce is None else (_hash(nonce),)
        row = self._call(function, request_id, ref, *number, *args,
                         columns="*, gateway_public.refusal_of($1, $2)")
        return (row["refusal_of"] or "unknown") if row[0] == "unknown" else row[0], row

    def _call(self, function: str, *args: Any, columns: str = "*") -> Mapping[str, Any]:
        marks = ", ".join(f"${i + 1}" for i in range(len(args) + 1))
        with self._lock:
            if self._closed or (self._loop is not None and self._pid != os.getpid()):
                raise PublicLinksUnavailable("the store is closed, or was opened before a fork")
            if self._loop is None:
                self._loop, self._pid = asyncio.new_event_loop(), os.getpid()
                threading.Thread(target=self._loop.run_forever, name="public-links-store", daemon=True).start()
            sql = f"SELECT {columns} FROM gateway_public.{function}({marks})"
            future = asyncio.run_coroutine_threadsafe(self._once(sql, (self.region, *args)), self._loop)
        try:
            rows = future.result(self.timeout_s + 0.2)  # the loop's own limit comes first
            if len(rows) == 1:
                return rows[0]
            failure = f"{len(rows)} rows"
        except Exception as exc:  # name and code only
            future.cancel()
            failure = f"{type(exc).__name__}/{getattr(exc, 'sqlstate', None)}"
        _log.warning("public link store call failed: call=%s error=%s", function, failure)
        # Outside the except block, so the driver's error is not chained to ours.
        raise PublicLinksUnavailable("the store did not answer")

    async def _once(self, sql: str, args: tuple) -> list[Any]:
        async with asyncio.timeout(self.timeout_s), self._slots:
            conn = self._idle.pop() if self._idle else await self._connect()
            try:
                rows = await conn.fetch(sql, *args)
            except BaseException:
                conn.terminate()  # its state is unknown; after a restart of the server the others are dead too
                self._drop_idle()
                raise
            self._idle.append(conn)
            return rows

    async def _connect(self) -> Any:
        import asyncpg

        # Every value is explicit, so no environment variable or password file can point the store elsewhere.
        given = {"port": 5432, "ssl": False, **await asyncio.to_thread(self._connect_args)}
        if set(given) != _CONNECT_KEYS or not all(given[k] for k in ("host", "user", "password", "database")):
            raise ValueError("connection settings need host, user, password and database")
        tls = given["ssl"]
        if given["host"] not in _LOOPBACK and not (isinstance(tls, ssl.SSLContext) and tls.check_hostname
                                                   and tls.verify_mode == ssl.CERT_REQUIRED):
            raise ValueError("a remote store needs TLS with a verified server name")
        limit = str(max(1, int(self.timeout_s * 900)))  # below our own limit, so the server gives up first
        conn = await asyncpg.connect(**given, server_settings={
            "application_name": "gateway_public", "statement_timeout": limit, "lock_timeout": limit,
            "idle_in_transaction_session_timeout": limit, "client_connection_check_interval": "1000",
            "synchronous_commit": "on", "default_transaction_isolation": "read committed"})
        try:
            if await conn.fetchval(_TOO_MUCH, list(FUNCTIONS)) is not False:
                raise LoginHasTooManyRights("the login may do more than run the functions")
        except BaseException:
            conn.terminate()
            raise
        return conn

    def _drop_idle(self) -> None:
        while self._idle:
            self._idle.pop().terminate()

    def close(self) -> None:
        with self._lock:
            if not self._closed and self._loop is not None and self._pid == os.getpid():
                self._loop.call_soon_threadsafe(lambda: (self._drop_idle(), self._loop.stop()))
            self._closed = True
