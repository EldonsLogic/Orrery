"""Durable regional budget store on PostgreSQL (PLT-011, ADR-0138) behind the `BudgetStore` port.

The rules live in SQL functions (`migrations/0001_budget_store.sql`, replaced in part by `0002_sent_holds.sql`, and
`0003_unsettled_charges.sql` for unsettled charges and the tenant latch): each port operation is one statement and so
one transaction, so a gateway that dies or hangs never holds a lock or leaves half a write. This module only calls them,
retries, and checks every answer. Every failure is `BudgetStoreUnavailable`, which the router turns into
`budget_refused`/`meter_unavailable`; no driver text leaves this module.

Retries are safe: the hold id, and an operation id for a commit or release, are made here once per call, and the
database answers a repeat with the first result. `HoldNotFound` is raised only when the database says so, never for an
unknown outcome, because the router then charges the cost again.

asyncpg is imported on first use, so the gateway package works without it.
"""
from __future__ import annotations

import asyncio
import json
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import datetime, timedelta
import errno
import logging
import math
import os
import ssl
import sys
import threading
import time
from typing import Any, Callable, Mapping, Sequence

from .budget_store import (
    Attribution,
    AttributionSummary,
    Backlog,
    BudgetStore,
    BudgetStoreUnavailable,
    CommitOutcome,
    Hold,
    HoldNotFound,
    LatchLog,
    OldestItem,
    OverrunAlert,
    OwedItem,
    Spend,
    TenantLatched,
    UnsettledCharge,
    _new_hold_id,
    check_settle_limit,
    new_op_id,
)
from .metering import LAYER_KINDS, BudgetLayer, BudgetPolicy, BudgetRefusedError
from .pricing import require_non_negative_int
from .release_journal import DiskRelease, ReleaseJournal

_log = logging.getLogger(__name__)
_CONNECT_KEYS = {"host", "port", "user", "password", "database", "ssl"}
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
# SQLSTATE classes where a repeat can succeed: connection, rollback (deadlock), resources, operator action; and 55P03
# (lock timeout); and 25006 (read only), because a commit can meet a demoted primary. Anything else (a refused login, a
# missing right, the wrong region) fails at once.
_RETRY_STATES = ("08", "40", "53", "57", "55P03", "25006")
# Errors after which the other idle connections are likely dead too (Eldon's #888 L1): no SQLSTATE (a broken socket,
# or our own time limit on a full attempt), connection failures, and a server shutting down or restarting. 57014 (a
# statement cancelled by its time limit) is not one of them: it ends only its own connection. Nor is our own clock on a
# last attempt cut short by the deadline, which can end before the server's limit does (Eldon's #915 D9).
_DEAD_SERVER_STATES = ("08", "57P01", "57P02", "57P03")
# A login that can do more than run the eight functions is a deployment mistake: refuse to work with it. It may be a
# member of gateway_budget_runtime only (so not of the owner role or pg_read_all_data, whether inherited or not), and
# neither of the two, nor PUBLIC, may own or be granted anything on a table, column or sequence of the schema. A
# database without the functions of migration 0005 is refused too (it could not write down a failed release), and so is
# one without the function of 0006 that owes a crash charge's alert (its sweep would charge without owing it), and one
# without the mark of 0010 that keeps a crash charge's usage event. Looking a function up needs no right to run it.
_ROLE_CHECK = """WITH mine AS (SELECT oid FROM pg_roles WHERE rolname IN (current_user, 'gateway_budget_runtime')
                           UNION ALL SELECT 0::oid)  -- 0 is PUBLIC
    SELECT EXISTS (SELECT FROM pg_roles r WHERE r.oid IN (SELECT oid FROM mine)
            AND (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole OR r.rolcreatedb OR r.rolreplication))
        OR EXISTS (SELECT FROM pg_roles r WHERE r.oid NOT IN (SELECT oid FROM mine) AND pg_has_role(r.oid, 'MEMBER'))
        OR has_schema_privilege('gateway_budget', 'CREATE')
        OR EXISTS (SELECT FROM pg_class c WHERE c.relnamespace = 'gateway_budget'::regnamespace AND (
            c.relowner IN (SELECT oid FROM mine)
            OR EXISTS (SELECT FROM aclexplode(c.relacl) a WHERE a.grantee IN (SELECT oid FROM mine))
            OR EXISTS (SELECT FROM pg_attribute t, aclexplode(t.attacl) a
                       WHERE t.attrelid = c.oid AND a.grantee IN (SELECT oid FROM mine))))
        OR EXISTS (SELECT FROM pg_proc p WHERE p.pronamespace = 'gateway_budget'::regnamespace
            AND has_function_privilege(p.oid, 'EXECUTE') AND p.proname NOT IN ('reserve_unless_latched',
                'commit_owing', 'charge_owing', 'release_hold', 'headroom', 'sweep', 'attribution_of',
                'mark_sent_owing', 'record_unsettled', 'settle_due', 'event_written', 'claim_owed', 'ack_owed',
                'release_owed', 'owed_of', 'record_release', 'backlog_age', 'due_tenants'))
        OR to_regprocedure('gateway_budget.record_release(text, text, text, text)') IS NULL
        OR to_regprocedure('gateway_budget.owe_estimate_charged(text[])') IS NULL
        OR to_regprocedure('gateway_budget.mark_sent_owing(text, text, text, jsonb)') IS NULL"""
# Owed alert kinds this gateway sends (migrations 0004 and 0006). A row of any other kind is logged, never sent and
# never cleared, so it waits for a gateway that knows it.
_ALERT_KINDS = ("overrun", "platform_over_cap", "estimate_charged")
# Releases one process keeps in memory while the database is out; more are dropped and logged (fail closed).
_MAX_KEPT_RELEASES = 10_000
# Kept releases one reservation writes down before it reserves: at most this many, and no new write after this time
# (as the router's owed delivery on a call), so the worst case is this time plus one attempt limit.
_FLUSH_ON_CALL = 20
_FLUSH_ON_CALL_S = 0.25
# Held-back sweeps that count for one kept release (its own write failed in them while the database took writes); the
# sweep in which every release still kept has this many goes on (README, "A release that failed").
_SWEEP_WAITS = 3
# Owed writes and removals of the release journal that one sweep queues again (part 7).
_JOURNAL_RETRY = 256
# SQLSTATE classes of a write that tell the database is out or takes no writes now (connection, read only, login,
# missing right or object, resources, system error, shutting down): such a failure never counts against the waits,
# unless another write of the same sweep went through.
_NO_WRITE_STATES = ("08", "25", "28", "3D", "42", "53", "57P0", "58")
_LAYERS = "${}::text[], ${}::text[], ${}::bigint[], ${}::bigint[]"
# Refused for what was sent (a data or integrity error, or a value the driver cannot encode), never for an outage.
_CONTENT_STATES = ("22", "23")


class _Refused(BudgetStoreUnavailable):
    """The database answered and refused this record for its content: trying it again changes nothing."""


class _Database:
    """A few connections on a private event loop thread, so the synchronous port gets a hard time limit."""

    def __init__(self, connect_args: Callable[[], Mapping[str, Any]], attempt_timeout_s: float, size: int) -> None:
        self._connect_args = connect_args
        self._attempt_s = attempt_timeout_s
        self._slots = asyncio.Semaphore(size)
        self._idle: list[Any] = []
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pid = 0
        self._closed = False

    def call(self, op: str, sql: str, args: Sequence[Any], deadline_s: float) -> list[Any]:
        with self._lock:
            if self._closed or (self._loop is not None and self._pid != os.getpid()):
                raise BudgetStoreUnavailable("budget store is closed, or was opened before a fork")
            if self._loop is None:
                self._loop, self._pid = asyncio.new_event_loop(), os.getpid()
                threading.Thread(target=self._loop.run_forever, name="budget-store", daemon=True).start()
            future = asyncio.run_coroutine_threadsafe(self._run(op, sql, args, deadline_s), self._loop)
        try:
            return future.result(deadline_s + 1.0)  # the loop's own limit comes first; this one never depends on it
        except FutureTimeout:
            pass
        finally:
            future.cancel()
        raise BudgetStoreUnavailable("budget store did not answer in time")

    async def _run(self, op: str, sql: str, args: Sequence[Any], deadline_s: float) -> list[Any]:
        end, pause, seen = time.monotonic() + deadline_s, 0.05, None
        while True:
            try:
                limit_s = min(self._attempt_s, max(0.0, end - time.monotonic()))
                async with asyncio.timeout(limit_s):
                    return await self._once(sql, args, limit_s >= self._attempt_s)
            except Exception as exc:
                # Name and code only: driver text can carry a host, a user or row values.
                state = getattr(exc, "sqlstate", None)
                seen = seen if state is None else str(state)  # the last code the server gave, for the sweep's wait
                refused = isinstance(exc, _Refused)
                # A refusal carries the driver error's type and code (N1 of #971), never its text.
                failure = str(exc) if refused else f"{type(exc).__name__}/{state}"
                retry = not refused and (str(state).startswith(_RETRY_STATES) if state is not None
                                         else not isinstance(exc, (ValueError, TypeError, LookupError, ImportError,
                                                                   BudgetStoreUnavailable)))
            # Raised outside the except block, so the driver's error is not chained to ours.
            if not retry or time.monotonic() + pause >= end:
                _log.warning("budget store call failed: op=%s error=%s", op, failure)
                if refused:
                    raise _Refused("refused")
                error = BudgetStoreUnavailable("budget store unavailable")
                error.sqlstate = seen  # the SQLSTATE code only, never the text; also when our clock cut the last try
                raise error
            await asyncio.sleep(pause)
            pause = min(pause * 2, 1.0)

    async def _once(self, sql: str, args: Sequence[Any], full: bool) -> list[Any]:
        """One attempt. `full`: it had the whole attempt limit, so a live server answers by its own limit."""
        async with self._slots:
            conn = self._idle.pop() if self._idle else await self._connect()
            try:
                rows = await conn.fetch(sql, *args)
            except BaseException as exc:
                conn.terminate()  # its state is unknown: never reused
                state = getattr(exc, "sqlstate", None)
                if (str(state).startswith(_CONTENT_STATES) if state is not None
                        else isinstance(exc, (ValueError, TypeError))):
                    raise _Refused(f"{type(exc).__name__}/{state}") from None  # the other connections are fine
                if state is None:
                    # Cancelled on a shortened attempt: our clock, not the server, ended it, so the others are kept.
                    if full or not isinstance(exc, asyncio.CancelledError):
                        self._drop_idle()  # silent on a full attempt, or a broken socket: the others are dead too
                elif str(state).startswith(_DEAD_SERVER_STATES):
                    self._drop_idle()  # after a database restart the others are dead too
                raise
            self._idle.append(conn)
            return rows

    async def _connect(self) -> Any:
        import asyncpg

        given = dict(await asyncio.to_thread(self._connect_args))
        # Every value is explicit, so no environment variable or password file can point the store elsewhere.
        if not set(given) <= _CONNECT_KEYS or not all(given.get(k) for k in ("host", "user", "password", "database")):
            raise ValueError("connection settings need host, user, password and database")
        tls = given.setdefault("ssl", False)
        given.setdefault("port", 5432)
        if not (given["host"] in _LOOPBACK or (isinstance(tls, ssl.SSLContext) and tls.check_hostname
                                               and tls.verify_mode == ssl.CERT_REQUIRED)):
            raise ValueError("a remote budget store needs TLS with a verified server name")
        # Below our own time limit, so the server ends a blocked statement first with a SQLSTATE (57014 or 55P03)
        # and the other idle connections are kept (Eldon's #915 change 2).
        limit = str(max(1, int(self._attempt_s * 750)))
        conn = await asyncpg.connect(**given, server_settings={
            # The server gives up when this client does, and a commit is on disk before it is reported.
            "application_name": "gateway_budget", "statement_timeout": limit, "lock_timeout": limit,
            "idle_in_transaction_session_timeout": limit, "client_connection_check_interval": "1000",
            "synchronous_commit": "on", "default_transaction_isolation": "read committed"})
        try:
            too_much = await conn.fetchval(_ROLE_CHECK)
        except BaseException:
            conn.terminate()
            raise
        if too_much is not False:
            conn.terminate()
            raise BudgetStoreUnavailable("the budget store role has more rights than it may have")
        return conn

    def _drop_idle(self) -> None:
        while self._idle:
            self._idle.pop().terminate()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._loop is not None and self._pid == os.getpid():
                self._loop.call_soon_threadsafe(lambda: (self._drop_idle(), self._loop.stop()))


class PostgresBudgetStore(BudgetStore):
    """One region's store. Holds and spend survive a restart and are shared by every gateway process on it.

    `region` must equal the region stamped in the database, checked on every call. `tenant_region` is the tenant
    registry's lookup (never a request): a tenant of another region, or one the lookup cannot place, is refused.
    Commit, release and `charge_unreserved` do not look it up: the call was placed in this region before it was sent,
    and a registry outage must not lose paid spend. `connect_args` returns host, port, user, password, database and
    ssl; it is called per connection, so a rotated password is picked up, and is never kept or logged. It must have a
    time limit of its own: a call that hangs cannot be cancelled and keeps one of the loop's few helper threads.

    A hold always has a TTL (contract section 6.3); `ttl_s=None` uses `default_ttl_s`. The hold TTL margin of the
    router must cover `settle_deadline_s`, the longest time a commit may take. A commit is retried for longer than a
    reservation because its money is already spent. `expires_at` on a hold is epoch seconds by the database's clock.
    """

    def __init__(self, *, region: str, connect_args: Callable[[], Mapping[str, Any]],
                 tenant_region: Callable[[str], str | None], default_ttl_s: float, retention_s: float = 3600.0,
                 attempt_timeout_s: float = 2.0, deadline_s: float = 4.0, settle_deadline_s: float = 15.0,
                 max_connections: int = 8, owed_lease_s: float = 60.0,
                 unsettled_retention_s: float = 90 * 86400.0, release_journal: ReleaseJournal | None = None) -> None:
        if sys.version_info < (3, 11):  # asyncio.timeout; without this every call would be refused, with no reason
            raise RuntimeError("the PostgreSQL budget store needs Python 3.11 or later")
        if not isinstance(region, str) or not region:
            raise ValueError("region must be a non-empty string")
        for value in (default_ttl_s, retention_s, attempt_timeout_s, deadline_s, settle_deadline_s, owed_lease_s,
                      unsettled_retention_s):
            _positive(value)
        if unsettled_retention_s < 7 * 86400:
            # A process may write down a charge again long after it first tried (`_pending`): a finished row pruned
            # before that repeat would latch its tenant for a person to decide (README, "Unsettled charges").
            raise ValueError("unsettled_retention_s must be at least 7 days")
        self._keep = timedelta(seconds=unsettled_retention_s)
        self._attempt_s = attempt_timeout_s
        if owed_lease_s > 3600:
            raise ValueError("owed_lease_s must be at most 3600")
        self._lease = timedelta(seconds=owed_lease_s)
        if release_journal is not None and release_journal.region != region:
            raise ValueError("the release journal belongs to another region")
        if settle_deadline_s > 60 or retention_s < 300:
            # A record pruned while its operation is still being retried could be charged twice.
            raise ValueError("settle_deadline_s must be at most 60 and retention_s at least 300")
        self.region = region
        self._tenant_region = tenant_region
        self._default_ttl_s = default_ttl_s
        self._retention = timedelta(seconds=retention_s)
        self._deadline_s = deadline_s
        self._settle_s = settle_deadline_s
        self._db = _Database(connect_args, attempt_timeout_s, max_connections)
        # Unsettled charges the database has not taken yet (it was out). In memory only: they die with the process.
        # PLT-028 seam: the audit spool will write each one to disk in `record_unsettled` and replay it on start.
        self._pending: dict[str, UnsettledCharge] = {}
        self._pending_lock = threading.Lock()
        # Pending charges the database refused for their content: only their own tenant's calls try them again, so
        # one bad record never costs every other tenant a failed write.
        self._refused: set[str] = set()
        self._latch_log = LatchLog(_log)
        # Releases the database did not confirm and that are not written down there yet, by operation id: (tenant,
        # hold). Also on disk when `release_journal` is given (part 7), and then taken up by another process's sweep or
        # start; without it a restart loses them and their holds are charged their estimate at the TTL, as before slice
        # C2 (README). Written down by the tenant's next reservation or by `sweep`; never refuses anyone.
        self._releases: dict[str, tuple[str, str]] = {}
        # By the same operation id: when a sweep last tried to write it (monotonic), and when a reservation did, so each
        # tries the releases it never tried first, then the one it tried longest ago. Two turn orders: a reservation's
        # try never moves a release back in the sweep's, so a tenant that reserves between sweeps keeps no release out
        # of the sweep's count (#1253 review, Low). Dropped with the release.
        self._release_tried: dict[str, float] = {}
        self._release_tried_on_call: dict[str, float] = {}
        # By the same operation id: (held-back sweeps that counted for this release, the count number that last changed
        # it), so a release never counts because of another, and sweeps that overlap count it once. Dropped with the
        # release; 0 again when a sweep goes on.
        self._release_waits: dict[str, tuple[int, int]] = {}
        # Raised by one whenever a sweep counts (`sweep`): a sweep counts a release only if it last changed before the
        # sweep began.
        self._sweep_counts = 0
        # Tenants whose last replay by the settle step failed (a lock it waited for, an outage): they go last on the
        # next pass, so one tenant never takes the step from the others. Only tenants still listed are kept.
        self._settle_failed: set[str] = set()
        self._journal = release_journal
        self._closing = False  # set by `close` under `_pending_lock`: a release kept after it reports itself
        self._taking = threading.Lock()  # one take-up at a time; an overlapping sweep waits (a reservation never)
        self._take_failed = False  # a take-up that fails is logged once until one works again
        if release_journal is None:
            _log.warning("budget hold releases that fail are kept in memory only, no release journal: region=%s",
                         region)
        else:  # before any sweep or reservation: each counts as a release kept now (its waits start at 0)
            for r in release_journal.take_up(_MAX_KEPT_RELEASES):
                self._releases[r.op_id] = (r.tenant_id, r.hold_id)

    def close(self) -> None:
        with self._pending_lock:
            self._closing = True
        if self._journal is not None:
            self._journal.close()  # lets the queued writes finish (bounded), then its locks go
        with self._pending_lock:
            lost = tuple(self._pending.values())
            releases = tuple(self._releases.items())
        off_disk = [op for op, _ in releases if self._journal is not None and not self._journal.on_disk(op)]
        if off_disk:
            _log.error("budget hold releases not on disk at close: count=%d ops=%s", len(off_disk),
                       ",".join(off_disk[:20]))
        for charge in lost:  # never written to the store: lost with this process (README)
            _log.error("unsettled budget charge lost at close, never written to the store: tenant=%s charge=%s "
                       "reason=lost_at_close", charge.tenant_id, charge.charge_id)
        for op_id, (tenant_id, hold_id) in releases:
            self._say_at_close(op_id, tenant_id, hold_id)
        self._db.close()

    def _say_at_close(self, op_id: str, tenant_id: str, hold_id: str) -> None:
        if self._journal is not None and self._journal.on_disk(op_id):  # the next start takes it up
            _log.warning("budget hold release left on disk at close, taken up at the next start: tenant=%s "
                         "hold=%s", tenant_id, hold_id)
        else:  # its hold counts until its TTL, then is charged its estimate
            _log.error("budget hold release lost at close, never written to the store: tenant=%s hold=%s",
                       tenant_id, hold_id)

    def _check_tenant(self, tenant_id: str) -> None:
        try:
            region = self._tenant_region(tenant_id)
        except Exception:
            region = None
        if region != self.region:
            raise BudgetStoreUnavailable("the tenant does not belong to this budget store's region")

    def _one(self, op: str, sql: str, args: Sequence[Any], deadline_s: float) -> Any:
        rows = self._db.call(op, sql, (self.region, *args), deadline_s)
        if len(rows) != 1:
            raise _odd(op)
        return rows[0]

    def reserve(self, tenant_id: str, layers: tuple[BudgetLayer, ...], *, cost_micro_usd: int, tokens: int,
                attribution: Attribution, ttl_s: float | None) -> Hold:
        _amounts(cost_micro_usd, tokens)
        ttl = _positive(self._default_ttl_s if ttl_s is None else ttl_s)
        columns = _columns(layers)
        self._check_tenant(tenant_id)
        self._flush_releases(tenant_id, _FLUSH_ON_CALL_S, _FLUSH_ON_CALL)  # bounded: a later call writes the rest
        self._flush(tenant_id)
        hold_id = _new_hold_id()
        for settled in (False, True):
            row = self._one("reserve", "SELECT * FROM gateway_budget.reserve_unless_latched($1, $2, $3, "
                            f"{_LAYERS.format(4, 5, 6, 7)}, $8, $9, $10, $11, $12)",
                            (hold_id, tenant_id, *columns, cost_micro_usd, tokens, attribution.agent_id,
                             attribution.grant_id, timedelta(seconds=ttl)), self._deadline_s)
            if row["status"] != "latched" or row["hold_id"] != hold_id:
                break
            if settled or self._settle(tenant_id):  # settled once, then asked once more
                raise TenantLatched("the tenant has an unsettled charge")
        self._latch_log.clear(tenant_id)  # not latched: a later latch is logged again
        if row["status"] == "held" and row["hold_id"] == hold_id and isinstance(row["expires_at"], datetime):
            return Hold(hold_id, tenant_id, cost_micro_usd, tokens, row["expires_at"].timestamp())
        if (row["status"] != "exceeded" or row["scope"] not in columns[0]
                or row["limit_kind"] not in ("cost_micro_usd", "total_tokens")):
            raise _odd("reserve")
        limit, current = _count("reserve", row["limit_value"]), _count("reserve", row["current_value"])
        shared = row["scope"] == "platform"  # its cap and spend include other tenants
        added = cost_micro_usd if row["limit_kind"] == "cost_micro_usd" else tokens
        raise BudgetRefusedError(
            f"{row['scope']} budget would be exceeded", reason="exceeded", scope=row["scope"], tenant_id=tenant_id,
            limit_kind=row["limit_kind"], limit_value=0 if shared else limit, current_value=0 if shared else current,
            projected_value=0 if shared else current + added)

    def commit(self, hold_id: str, *, tenant_id: str, cost_micro_usd: int, tokens: int,
               op_id: str | None = None, event: Mapping[str, Any] | None = None,
               owed_by: str | None = None) -> CommitOutcome:
        _amounts(cost_micro_usd, tokens)
        row = self._one("commit", "SELECT * FROM gateway_budget.commit_owing($1, $2, $3, $4, $5, $6, $7::jsonb, $8, "
                        "$9)",
                        (hold_id, tenant_id, op_id or new_op_id(), cost_micro_usd, tokens, _event(event), owed_by,
                         self._lease), self._settle_s)
        if row["status"] == "not_found" and row["hold_id"] == hold_id:
            raise HoldNotFound("hold is unknown, already ended, or not this tenant's")
        return _outcome("commit", row, hold_id, tenant_id, cost_micro_usd, tokens)

    def charge_unreserved(self, tenant_id: str, layers: tuple[BudgetLayer, ...], *, cost_micro_usd: int,
                          tokens: int, attribution: Attribution, late: bool = False,
                          op_id: str | None = None, event: Mapping[str, Any] | None = None,
                          owed_by: str | None = None) -> CommitOutcome:
        _amounts(cost_micro_usd, tokens)
        columns = _columns(layers)
        hold_id = op_id or new_op_id()  # also the hold id, the same on every retry
        try:
            row = self._one("charge", "SELECT * FROM gateway_budget.charge_owing($1, $2, $3, "
                            f"{_LAYERS.format(4, 5, 6, 7)}, $8, $9, $10, $11, $12, $13::jsonb, $14, $15)",
                            (hold_id, tenant_id, *columns, cost_micro_usd, tokens, attribution.agent_id,
                             attribution.grant_id, late, _event(event), owed_by, self._lease), self._settle_s)
            return _outcome("charge", row, hold_id, tenant_id, cost_micro_usd, tokens)
        except BudgetStoreUnavailable:
            # The caller never learns this id, and an operator needs it to see whether the charge landed (README).
            _log.error("budget store charge has no known outcome: id=%s", hold_id)
            raise

    def mark_sent(self, hold_id: str, *, tenant_id: str, event: Mapping[str, Any] | None = None) -> None:
        """As the port says. The database refuses a mark without the usage event its crash charge owes, or with one
        that is not the hold's own estimate (migration 0010), so no sent hold is ever charged without its event."""
        self._check_tenant(tenant_id)  # before money is spent, as for a reservation
        row = self._one("mark", "SELECT * FROM gateway_budget.mark_sent_owing($1, $2, $3, $4::jsonb)",
                        (hold_id, tenant_id, _event(event)), self._deadline_s)
        if not isinstance(row["marked"], bool):
            raise _odd("mark")
        if not row["marked"]:
            raise HoldNotFound("hold is unknown, already ended, or not this tenant's")

    def release(self, hold_id: str, *, tenant_id: str) -> bool:
        """As the port says. When the outcome is unknown (the database is out, did not answer in time, or answered
        oddly), the release is written down to be retried with the same operation id, so it lands once (slice C2), and
        the error is raised: the hold is not known to have ended free."""
        op_id = new_op_id()  # once per release: every retry, here or in the database, repeats it
        asked_ms = int(time.time() * 1000)  # the gateway's time of the release, kept on disk with it
        try:
            row = self._one("release", "SELECT * FROM gateway_budget.release_hold($1, $2, $3, $4)",
                            (hold_id, tenant_id, op_id), self._deadline_s)
            if not isinstance(row["released"], bool):
                raise _odd("release")
        except _Refused:
            raise  # refused for its content: a retry would be refused the same way
        except BudgetStoreUnavailable:
            self._keep_release(op_id, tenant_id, hold_id, asked_ms)
            raise
        return row["released"]

    def _keep_release(self, op_id: str, tenant_id: str, hold_id: str, asked_ms: int) -> None:
        # With a journal and room, queued for the disk first, so its write runs while the store gets one short try to
        # write it down (a release that waited for its hold's lock fails while this lands); a try that lands removes
        # the file again. Else kept in this process, and on disk: synced before this returns, or an alarm. Never raises.
        submitted, ticket = False, None
        if self._journal is not None:
            with self._pending_lock:
                submitted = not self._closing and len(self._releases) < _MAX_KEPT_RELEASES
            if submitted:  # None when not queued: a full line makes it owed, written by the next sweep
                ticket = self._journal.submit(DiskRelease(op_id, tenant_id, hold_id, asked_ms))
        try:
            self._write_release(op_id, tenant_id, hold_id, self._attempt_s)
            if self._journal is not None:
                self._journal.forget(op_id)  # queued after its write, so the file never outlives the confirm
            return
        except _Refused:
            _log.error("budget hold release refused by the store, not retried: tenant=%s hold=%s", tenant_id, hold_id)
            if self._journal is not None:
                self._journal.set_aside(op_id)
            return
        except Exception:
            pass
        with self._pending_lock:
            closing = self._closing
            kept = not closing and (submitted or len(self._releases) < _MAX_KEPT_RELEASES)
            if kept and self._journal is not None and not submitted:  # room came back during the try: queued
                submitted = True  # here, before it is listed, so a later removal never overtakes its write
                ticket = self._journal.submit(DiskRelease(op_id, tenant_id, hold_id, asked_ms))
            if kept:
                self._releases[op_id] = (tenant_id, hold_id)
        if submitted and not closing:  # waited for outside the lock: a slow disk never stops a reservation
            if ticket is None or not ticket.wait(self._journal.wait_s):
                why = "not_queued" if ticket is None else ticket.reason
                state = "not yet on disk, its write may still land" if why == "timeout" else "not on disk"
                _log.error("budget hold release %s, kept in this process: tenant=%s hold=%s reason=%s", state,
                           tenant_id, hold_id, why)
        if closing:  # after the close took its list: said here, in the same words
            if ticket is not None:
                ticket.wait(self._journal.wait_s)
            self._say_at_close(op_id, tenant_id, hold_id)
        elif kept:
            _log.warning("budget hold release kept in this process, retried later: tenant=%s hold=%s", tenant_id,
                         hold_id)
        else:  # fail closed: the hold counts until its TTL, then is charged its estimate
            _log.error("budget hold release dropped, too many kept in this process: tenant=%s hold=%s", tenant_id,
                       hold_id)

    def _write_release(self, op_id: str, tenant_id: str, hold_id: str, deadline_s: float) -> bool:
        row = self._one("record_release", "SELECT * FROM gateway_budget.record_release($1, $2, $3, $4)",
                        (op_id, tenant_id, hold_id), deadline_s)
        if not isinstance(row["due"], bool):
            raise _odd("record_release")
        return row["due"]

    def _flush_releases(self, tenant_id: str | None, budget_s: float, limit: int,
                        every: bool = False) -> tuple[dict[str, str | None], int]:
        """Writes down the releases this process kept (one tenant's, or with None all of them), each with its own
        operation id, at most `limit` of them and no new write after `budget_s` (each write has one attempt limit), so
        a reservation stays fast however many are kept; what is left is written by a later call. Never raises and
        never refuses: a kept release only counts a hold for longer. A write that fails for an outage stops the flush,
        or with `every` (the sweep) moves that release to the back and the next is still tried. One refused for
        its content is dropped and logged. Those never tried by a flush of the same kind (the sweep, or a
        reservation) go first, then the one that kind tried longest ago.
        Returns the SQLSTATE code of each write that failed, by its operation id (None when it had none), and how many
        it wrote down."""
        end, failures, written = time.monotonic() + budget_s, {}, 0
        tried = self._release_tried if every else self._release_tried_on_call
        with self._pending_lock:
            kept = [(op, t, h) for op, (t, h) in self._releases.items() if tenant_id is None or t == tenant_id]
            kept.sort(key=lambda k: (k[0] in tried, tried.get(k[0], 0.0)))
        for op_id, tenant, hold_id in kept[:limit]:
            if time.monotonic() >= end:
                break
            with self._pending_lock:
                if op_id in self._releases:
                    tried[op_id] = time.monotonic()
            try:
                self._write_release(op_id, tenant, hold_id, self._attempt_s)
            except _Refused:
                _log.error("budget hold release refused by the store, not retried: tenant=%s hold=%s", tenant, hold_id)
                if self._journal is not None:
                    self._journal.set_aside(op_id)  # kept for a person, never taken up again
            except Exception as exc:
                with self._pending_lock:  # the sweep's turn: to the back, unless another thread has written it
                    if every and self._releases.pop(op_id, None) is not None:
                        self._releases[op_id] = (tenant, hold_id)
                failures[op_id] = getattr(exc, "sqlstate", None)
                if not every:
                    break
                continue
            else:
                written += 1
                if self._journal is not None:
                    self._journal.forget(op_id)  # after the database confirmed it, queued after its write
            with self._pending_lock:
                self._releases.pop(op_id, None)
                self._release_tried.pop(op_id, None)
                self._release_tried_on_call.pop(op_id, None)
                self._release_waits.pop(op_id, None)
        return failures, written

    def headroom(self, tenant_id: str, layers: tuple[BudgetLayer, ...]) -> Spend | None:
        columns = _columns(layers)
        self._check_tenant(tenant_id)
        capped = [any(cap is not None for cap in column) for column in columns[2:]]
        if not any(capped):
            return None
        row = self._one("headroom", f"SELECT * FROM gateway_budget.headroom($1, $2, {_LAYERS.format(3, 4, 5, 6)})",
                        (tenant_id, *columns), self._deadline_s)
        return Spend(*(_count("headroom", row[key]) if has_cap else -1
                       for key, has_cap in zip(("cost", "tokens"), capped)))

    def sweep(self) -> tuple[str, ...]:
        """With a release journal, first takes up the releases on disk of processes gone since (part 7, never raises);
        tries once to write down each release this process kept (none started after `deadline_s`), queues again the
        journal's writes and removals that failed (at most `_JOURNAL_RETRY`), then, in the
        database: retries at most 50 written-down releases; prunes finished unsettled rows; charges sent holds past
        their TTL their estimate once and ends unsent ones free, except a hold whose release is written down and
        still due (it waits for its release); each charge owes one `estimate_charged` alert in the same transaction
        (migration 0006) and the usage event kept at its mark (0010), sent by `deliver_owed`; prunes old hold
        records (README). While a release is still kept here after that write, this sweep charges nothing (unless it
        goes on, below): it logs the ids and fails
        (BudgetStoreUnavailable), so the housekeeper backs off and its stale alarm sees it. A release refused for its
        content is dropped, so it never holds the charge back. Each kept release has its own count of held-back
        sweeps: a sweep adds one for each release whose own write failed in it, when no failure came from a database
        that is out or takes no writes (`_NO_WRITE_STATES`) unless another write of the same sweep went through, and
        the database then answers that it takes writes; a release kept later starts at 0, one written down or dropped
        takes its count with it, and sweeps that overlap count a release once. The sweep that adds one and leaves
        every release still kept at `_SWEEP_WAITS` or more goes on (logged at error level with ids) and sets their
        counts to 0, also when its call fails. The releases stay kept and retried. A release kept by another process,
        or by this one after the sweep read the kept releases, does not protect its hold from this sweep. Caps do not
        depend on it. At most 1000 holds or rows per step and call, so run it on a schedule (`BudgetHousekeeper`)."""
        with self._pending_lock:
            began = self._sweep_counts
        if self._journal is not None:
            self._take_up_more()
        failures, written = self._flush_releases(None, self._deadline_s, _MAX_KEPT_RELEASES, every=True)
        if self._journal is not None:
            self._journal.retry(_JOURNAL_RETRY)  # after the flush: only what is still kept goes to the disk again
        coded = any(s is not None and str(s).startswith(_NO_WRITE_STATES) for s in failures.values())
        counts = bool(failures) and (not coded or written > 0) and self._takes_writes()
        with self._pending_lock:
            kept, counted = dict(self._releases), False
            if counts:
                self._sweep_counts += 1
                for op_id in failures:
                    waits, changed = self._release_waits.get(op_id, (0, 0))
                    if op_id in kept and changed <= began:  # not counted by a sweep that overlapped this one
                        self._release_waits[op_id] = (waits + 1, self._sweep_counts)
                        counted = True
            least = min((self._release_waits.get(op_id, (0, 0))[0] for op_id in kept), default=0)
            goes_on = counted and least >= _SWEEP_WAITS
            if goes_on:
                for op_id in kept:
                    self._release_waits[op_id] = (0, self._sweep_counts)
            untried = sum(op_id not in self._release_tried for op_id in kept)
        if kept:
            named = next((op for op in failures if op in kept), next(iter(kept)))  # the first whose write failed
            (tenant, hold_id), code = kept[named], failures.get(named) or "none"
            if not goes_on:
                _log.warning("budget sweep charged nothing, releases still kept in this process: region=%s kept=%d "
                             "tenant=%s hold=%s code=%s untried=%d", self.region, len(kept), tenant, hold_id, code,
                             untried)
                raise BudgetStoreUnavailable("releases are still kept in this process")
            _log.error("budget sweep goes on with releases still kept in this process: region=%s kept=%d tenant=%s "
                       "hold=%s sweeps=%d code=%s", self.region, len(kept), tenant, hold_id, least, code)
        rows = self._db.call("sweep", "SELECT * FROM gateway_budget.sweep($1, $2, $3)",
                             (self.region, self._retention, self._keep), self._deadline_s)
        return tuple(row[0] for row in rows)

    def _take_up_more(self) -> None:
        """Takes up releases on disk of processes gone since this one started (or left for room), before the sweep
        writes down or charges anything, into the same list; never raises and never stops the sweep. The room is
        read under the lock and the releases added under it after the disk was read, without a second look: a
        release kept meanwhile by a failed `release` may pass the 10,000 by that many."""
        with self._taking:  # an overlapping sweep waits here, so it never charges a hold whose release is being read
            on_disk = self._journal.on_disk_count()
            with self._pending_lock:
                room = _MAX_KEPT_RELEASES - max(len(self._releases), on_disk)
            try:
                found = self._journal.take_up(room)
            except Exception as exc:
                if not self._take_failed:
                    _log.error("budget release journal take-up failed in the sweep: region=%s error=%s", self.region,
                               errno.errorcode.get(getattr(exc, "errno", None) or 0, type(exc).__name__))
                self._take_failed = True
                return
            self._take_failed = False
            with self._pending_lock:
                for r in found:
                    self._releases.setdefault(r.op_id, (r.tenant_id, r.hold_id))

    def _takes_writes(self) -> bool:
        """Whether the database answers (one attempt) and takes writes: not read only and not a standby."""
        try:
            rows = self._db.call("probe", "SELECT current_setting('transaction_read_only') = 'off' "
                                 "AND NOT pg_is_in_recovery()", (), self._attempt_s)
        except Exception:
            return False
        return len(rows) == 1 and rows[0][0] is True

    def refused_charges(self) -> tuple[int, OldestItem | None]:
        with self._pending_lock:
            refused = [c for c in self._pending.values() if c.charge_id in self._refused]
        if not refused:
            return 0, None
        first = min(refused, key=lambda c: (c.started, c.charge_id))
        return len(refused), OldestItem(first.charge_id, "refused", first.tenant_id,
                                        max(0.0, time.monotonic() - first.started))

    def attribution(self, tenant_id: str) -> AttributionSummary:
        self._check_tenant(tenant_id)
        rows = self._db.call("attribution", "SELECT * FROM gateway_budget.attribution_of($1, $2)",
                             (self.region, tenant_id), self._deadline_s)
        spent: dict[str, dict[str, Spend]] = {"agent": {}, "grant": {}}
        held: dict[str, dict[str, Spend]] = {"agent": {}, "grant": {}}
        for row in rows:
            if row["dim"] not in spent or not isinstance(row["id"], str):
                raise _odd("attribution")
            if row["cost"] is not None:
                spent[row["dim"]][row["id"]] = Spend(_count("attribution", row["cost"]),
                                                     _count("attribution", row["tokens"]))
            held[row["dim"]][row["id"]] = Spend(_count("attribution", row["held_cost"]),
                                                _count("attribution", row["held_tokens"]))
        return AttributionSummary(tenant_id, spent["agent"], spent["grant"], held["agent"], held["grant"])

    def record_unsettled(self, charge: UnsettledCharge) -> None:
        with self._pending_lock:  # pending from the start: this process refuses the tenant while the write runs
            self._pending.setdefault(charge.charge_id, charge)
        try:
            due = self._write(charge, self._deadline_s)
        except _Refused:
            with self._pending_lock:
                self._refused.add(charge.charge_id)
            self._latch_log.tell(charge.tenant_id, (charge,), "refused_by_store")
            return
        except Exception:
            self._latch_log.tell(charge.tenant_id, (charge,), "kept_in_process")
            return
        with self._pending_lock:
            self._pending.pop(charge.charge_id, None)
        # A usage event of this tenant alone is moved into `owed` by 0004's trigger and stops nobody (fix round 1 of
        # #988), though 0003's function answers `due` for every new row: no latch line for it.
        owed_only = not charge.charge_due and isinstance(charge.event, Mapping) and (
            charge.event.get("tenant_id") == charge.tenant_id)
        if due and not owed_only:
            self._latch_log.tell(charge.tenant_id, (charge,), "recorded")

    def _write(self, c: UnsettledCharge, deadline_s: float) -> bool:
        try:  # a value that cannot be sent is this record's fault, not an outage
            layers = _columns(c.layers) if c.hold_id is None else (None, None, None, None)
            _amounts(c.cost_micro_usd, c.tokens)
            _amounts(c.estimate.cost_micro_usd, c.estimate.tokens)
            event = None if c.event is None else json.dumps(c.event, sort_keys=True)
        except Exception:
            raise _Refused("unsendable") from None
        age = timedelta(seconds=max(0.0, time.monotonic() - c.started))  # since the operation was first tried
        row = self._one("record", "SELECT * FROM gateway_budget.record_unsettled($1, $2, $3, $4, $5, $6, $7, "
                        f"$8, {_LAYERS.format(9, 10, 11, 12)}, $13, $14, $15, $16, $17, $18, $19::jsonb, $20)",
                        (c.charge_id, c.tenant_id, c.hold_id, c.cost_micro_usd, c.tokens, c.estimate.cost_micro_usd,
                         c.estimate.tokens, *layers, c.attribution.agent_id, c.attribution.grant_id, c.late,
                         c.call_id, c.charge_due, c.event_due, event, age), deadline_s)
        if not isinstance(row["due"], bool):
            raise _odd("record")
        return row["due"]

    def _flush(self, tenant_id: str | None, refuse: bool = True) -> tuple[UnsettledCharge, ...]:
        """Writes what the database did not take yet, before any reservation; refuses this tenant if one of its own is
        still not written (or, with `refuse=False`, returns them). With None (the settle step) it writes every tenant's
        that was not refused for its content. While the database is out a reservation waits for
        at most one failed write: the failed charge goes last. A charge refused for its content is tried again only
        for its own tenant (each of them, once per call of that tenant)."""
        with self._pending_lock:
            pending = [c for c in self._pending.values()
                       if c.tenant_id == tenant_id or c.charge_id not in self._refused]
        for charge in pending:
            try:
                self._write(charge, self._deadline_s)
            except _Refused:
                with self._pending_lock:
                    self._refused.add(charge.charge_id)
                continue  # the database is up: the next one may still go in
            except Exception:
                with self._pending_lock:
                    if self._pending.pop(charge.charge_id, None) is not None:
                        self._pending[charge.charge_id] = charge
                break
            with self._pending_lock:
                self._pending.pop(charge.charge_id, None)
                self._refused.discard(charge.charge_id)
        with self._pending_lock:
            own = tuple(c for c in self._pending.values() if c.tenant_id == tenant_id)
        if own and refuse:
            self._latch_log.tell(tenant_id, own, "not_written")
            raise TenantLatched("an unsettled charge of the tenant is not written down yet")
        return own

    def _settle(self, tenant_id: str, deadline_s: float | None = None) -> tuple[UnsettledCharge, ...]:
        rows = self._db.call("settle", "SELECT * FROM gateway_budget.settle_due($1, $2)", (self.region, tenant_id),
                             self._settle_s if deadline_s is None else deadline_s)
        left = tuple(_unsettled(row, tenant_id) for row in rows)
        self._latch_log.tell(tenant_id, left)  # `stuck`, `meter` (event owed) or `commit` (the replay failed)
        return left

    def settle_unsettled(self, tenant_id: str) -> tuple[UnsettledCharge, ...]:
        """As the port says; the tenant's charges this process has not written yet come first, so an operator sees
        them, also while the database is out."""
        self._check_tenant(tenant_id)
        own = self._flush(tenant_id, refuse=False)
        try:
            return own + self._settle(tenant_id)
        except BudgetStoreUnavailable:
            if own:
                return own
            raise

    def settle_all(self, limit: int) -> tuple[UnsettledCharge, ...]:
        """As the port says. First writes down the charges this process kept (any tenant's, not one the database refused
        for its content), then lists up to `limit` tenants of the region with a charge due (`due_tenants`, migration
        0008) and replays each with `settle_due`, each in its own transaction with one attempt limit, no new tenant
        after `settle_deadline_s`. A tenant whose replay fails (a lock it waited for, an outage) is logged (its id and
        the error class), the next one is tried, and it goes last on the next pass; it raises only when the list fails
        or every replay it tried failed. No tenant check: a tenant gone from the directory is still settled, as
        `sweep` charges it."""
        check_settle_limit(limit)
        self._flush(None, refuse=False)
        with self._pending_lock:
            failed_before = set(self._settle_failed)
        ask = min(1000, limit + len(failed_before))
        rows = self._db.call("due_tenants", "SELECT * FROM gateway_budget.due_tenants($1, $2)", (self.region, ask),
                             self._deadline_s)
        try:
            listed = [_text(row[0]) for row in rows]
        except (TypeError, ValueError, KeyError, IndexError):
            raise _odd("due_tenants") from None
        if len(listed) > ask or len(set(listed)) != len(listed):
            raise _odd("due_tenants")
        tenants = ([t for t in listed if t not in failed_before] + [t for t in listed if t in failed_before])[:limit]
        end, left, tried, failed = time.monotonic() + self._settle_s, [], set(), set()
        for tenant_id in tenants:
            if time.monotonic() >= end:
                break
            tried.add(tenant_id)
            try:
                left.extend(self._settle(tenant_id, self._attempt_s))
            except Exception as exc:  # any failure of one tenant (an outage, an odd row) never ends the step
                failed.add(tenant_id)
                _log.warning("budget settle step: replay failed: tenant=%s error=%s", tenant_id, type(exc).__name__)
        with self._pending_lock:
            self._settle_failed = ((self._settle_failed & set(listed)) - (tried - failed)) | failed
        if tried and failed == tried:
            raise BudgetStoreUnavailable("no due charge could be replayed")
        return tuple(left)

    def mark_event_written(self, tenant_id: str, charge_id: str, event_id: str) -> bool:
        self._check_tenant(tenant_id)
        if not isinstance(event_id, str) or not event_id:
            raise ValueError("the event id that was written is required")
        row = self._one("event", "SELECT * FROM gateway_budget.event_written($1, $2, $3, $4)",
                        (tenant_id, charge_id, event_id), self._deadline_s)
        if not isinstance(row["done"], bool):
            raise _odd("event")
        return row["done"]

    def claim_owed(self, tenant_id: str | None, *, claim: str, limit: int = 100,
                   events_only: bool = False) -> tuple[OwedItem, ...]:
        if tenant_id is not None:
            self._check_tenant(tenant_id)
        rows = self._db.call("claim", "SELECT * FROM gateway_budget.claim_owed($1, $2, $3, $4, $5, $6)",
                             (self.region, tenant_id, claim, self._lease, limit, bool(events_only)),
                             self._deadline_s)
        if len(rows) > limit or any(r["claim"] != claim or (events_only and r["kind"] != "event") for r in rows):
            raise _odd("claim")
        return tuple(_owed_item(r, tenant_id) for r in rows)

    def ack_owed(self, tenant_id: str, claim: str, keys: tuple[tuple[str, str], ...]) -> int:
        row = self._one("ack", "SELECT * FROM gateway_budget.ack_owed($1, $2, $3, $4::text[], $5::text[])",
                        (tenant_id, claim, [k[0] for k in keys], [k[1] for k in keys]), self._deadline_s)
        return _count("ack", row["acked"])

    def release_owed(self, tenant_id: str, claim: str, keys: tuple[tuple[str, str], ...]) -> int:
        row = self._one("release", "SELECT * FROM gateway_budget.release_owed($1, $2, $3, $4::text[], $5::text[])",
                        (tenant_id, claim, [k[0] for k in keys], [k[1] for k in keys]), self._deadline_s)
        return _count("release", row["released"])

    def owed(self, tenant_id: str) -> tuple[OwedItem, ...]:
        self._check_tenant(tenant_id)
        rows = self._db.call("owed", "SELECT * FROM gateway_budget.owed_of($1, $2)", (self.region, tenant_id),
                             self._deadline_s)
        return tuple(_owed_item(r, tenant_id) for r in rows)

    def backlog(self) -> Backlog:
        """As the port says, from the database (migrations 0007 and 0008; a database without them fails here only, never
        a call). Releases kept only in this process's memory are not in it until they are written down (`sweep` writes
        them), nor are charges kept there (the settle step writes them)."""
        row = self._db.call("backlog", "SELECT * FROM gateway_budget.backlog_age($1)", (self.region,),
                            self._deadline_s)
        if len(row) != 1:
            raise _odd("backlog")
        row = row[0]
        try:
            owed, due = _count("backlog", row["owed"]), _count("backlog", row["releases_due"])
            oldest_owed = None if row["owed_id"] is None else OldestItem(
                _text(row["owed_id"]), _text(row["owed_kind"]), _text(row["owed_tenant"]), _age(row["owed_age_s"]))
            oldest_release = None if row["release_op"] is None else OldestItem(
                _text(row["release_op"]), "release", _text(row["release_tenant"]), _age(row["release_age_s"]),
                _text(row["release_hold"]))
            charges = _count("backlog", row["charges_due"])
            if row["due_charge"] is not None and row["due_stage"] not in ("commit", "stuck", "meter"):
                raise ValueError("not a stage")
            oldest_charge = None if row["due_charge"] is None else OldestItem(
                _text(row["due_charge"]), row["due_stage"], _text(row["due_tenant"]), _age(row["due_age_s"]))
        except (TypeError, ValueError, KeyError):  # KeyError: a database of version 7
            raise _odd("backlog") from None
        if ((oldest_owed is None) != (owed == 0) or (oldest_release is None) != (due == 0)
                or (oldest_charge is None) != (charges == 0)):
            raise _odd("backlog")
        return Backlog(owed, due, oldest_owed, oldest_release, charges, oldest_charge)


def _text(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("not an id")
    return value


def _age(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("not an age")
    return max(0.0, float(value))


def _unsettled(row: Any, tenant_id: str) -> UnsettledCharge:
    flags = (row["late"], row["charge_due"], row["event_due"], row["hold_missing"])
    if (row["tenant_id"] != tenant_id or not all(isinstance(f, bool) for f in flags)
            or not (row["charge_due"] or row["event_due"])):
        raise _odd("settle")
    layers = tuple(BudgetLayer(k, i, BudgetPolicy(max_cost_micro_usd=c, max_total_tokens=t))
                   for k, i, c, t in zip(*(row[n] or () for n in ("kinds", "ids", "max_cost", "max_tokens"))))
    return UnsettledCharge(row["charge_id"], tenant_id, row["hold_id"], _count("settle", row["cost"]),
                           _count("settle", row["tokens"]),
                           Spend(_count("settle", row["est_cost"]), _count("settle", row["est_tokens"])), layers,
                           Attribution(row["agent_id"], row["grant_id"]), row["late"], row["call_id"],
                           row["charge_due"], row["event_due"], row["hold_missing"],
                           None if row["event"] is None else json.loads(row["event"]))


def _event(event: Mapping[str, Any] | None) -> str | None:
    try:
        return None if event is None else json.dumps(event, sort_keys=True, allow_nan=False)
    except Exception:
        raise _Refused("unsendable") from None


def _owed_item(row: Any, tenant_id: str | None) -> OwedItem:
    """An owed row as the port's item. One of another tenant than asked for is odd (fails closed). One that is not
    whole is logged and comes back with no event or alert, so it is never sent and the run goes past it (Eldon's Low 6
    on #988: one bad row no longer fails the batch of every tenant)."""
    kind, tenant = row["kind"], row["tenant_id"]
    if (tenant_id is not None and tenant != tenant_id) or not isinstance(tenant, str) or not tenant:
        raise _odd("owed")
    tries = row["tries"]
    tries = tries if isinstance(tries, int) and not isinstance(tries, bool) and tries >= 0 else 0
    try:
        return _owed_whole(row, kind, tenant, tries)
    except Exception:
        _log.error("budget store gave an unexpected answer: op=owed tenant=%s owed_id=%s", tenant, row["owed_id"])
        return OwedItem(str(row["owed_id"]), str(kind), tenant, tries=tries)


def _owed_whole(row: Any, kind: str, tenant: str, tries: int) -> OwedItem:
    def n(value: object) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("not a count")
        return value
    n(row["tries"])
    if kind == "event":
        event = json.loads(row["event"]) if isinstance(row["event"], str) else None
        if not isinstance(event, dict) or event.get("tenant_id") != tenant:
            raise ValueError("not this tenant's event")
        return OwedItem(row["owed_id"], kind, tenant, event=event, tries=tries)
    if kind not in _ALERT_KINDS or not isinstance(row["late"], bool):
        raise ValueError("not an alert")
    alert = OverrunAlert(kind, tenant, row["owed_id"], n(row["over_cost"]), n(row["over_tokens"]), row["late"])
    return OwedItem(row["owed_id"], kind, tenant, alert=alert, tries=tries)


def _odd(op: str) -> BudgetStoreUnavailable:
    _log.error("budget store gave an unexpected answer: op=%s", op)
    return BudgetStoreUnavailable("budget store gave an unexpected answer")


def _count(op: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _odd(op)
    return value


def _amounts(cost_micro_usd: object, tokens: object) -> None:
    require_non_negative_int("cost_micro_usd", cost_micro_usd)
    require_non_negative_int("tokens", tokens)


def _positive(seconds: float) -> float:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("a time in seconds must be a positive, finite number")
    return seconds


def _columns(layers: tuple[BudgetLayer, ...]) -> tuple[list[Any], list[Any], list[Any], list[Any]]:
    kinds = [layer.kind for layer in layers]
    if len(set(kinds)) != len(kinds) or not set(kinds) <= set(LAYER_KINDS):
        raise ValueError("each budget layer kind may appear once, and must be a known kind")
    return (kinds, [layer.layer_id for layer in layers], [layer.policy.max_cost_micro_usd for layer in layers],
            [layer.policy.max_total_tokens for layer in layers])


def _outcome(op: str, row: Any, hold_id: str, tenant_id: str, cost: int, tokens: int) -> CommitOutcome:
    late, over_cap = row["late"], row["platform_over_cap"]
    if (row["status"] != "ok" or row["hold_id"] != hold_id or not isinstance(late, bool)
            or not isinstance(over_cap, bool) or not isinstance(row["backlog"], bool)):
        raise _odd(op)
    over = _count(op, row["over_cost"]), _count(op, row["over_tokens"])
    # A late commit of a sent hold overruns only by what exceeds its estimate (Q-923), so for a commit `late` no longer
    # means the whole cost is overrun. A late charge without a hold still is (#915 change 3).
    if (over[0] > cost or over[1] > tokens or (op == "charge" and late and over != (cost, tokens))
            or (over_cap and over == (0, 0))):
        raise _odd(op)
    kinds = (("overrun",) if over != (0, 0) or late else ()) + (("platform_over_cap",) if over_cap else ())
    return CommitOutcome(hold_id, late, *over, tuple(OverrunAlert(kind, tenant_id, hold_id, *over, late)
                                                     for kind in kinds), row["backlog"])
