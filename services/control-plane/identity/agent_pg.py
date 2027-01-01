"""The durable agent store on PostgreSQL, one database per country region (PLT-056, Proposed ADR-0120 item 7), built like
the channel stores of OPR-015 (ADR-0151).

Identity holds three logins and uses the one that fits the verified caller: `runtime` starts a run and ends its own,
`control` ends any run and stops grants and schedules, `identity` does the rest. The runtime itself has no login. A login
that may do more than its role's functions is refused.

Every call first asks the witness, which is on another server, how many writes this company had made. A store that is
behind it is an old copy, and refuses. After a write the witness is raised before the call returns. When the witness
cannot be reached every call fails, reads too, so nothing runs on an old copy unnoticed. One call has three steps at
most, each with its own limit: together they stay under REGISTRY_MAX_WAIT. Nothing is tried twice, because the answer of
a write that was lost on the way is not known.

asyncpg is imported on first use, so the package works without it."""

import asyncio
import logging
import os
import ssl
import threading
from typing import Callable, Mapping, Optional

from .agent_store import ENDS, STOPPED, AgentStop, ConfirmedSchedule, check_release, check_terms
from .agent_tokens import AgentGrant
from .errors import IdentityError
from .run_registry import AgentRun, RunStatus

log = logging.getLogger("identity.agent_pg")
STORE_S, WITNESS_S, MARGIN_S = 0.8, 0.35, 0.05  # 1.65 s for a write with both of its witness calls
_LOOPBACK = {"127.0.0.1", "::1", "localhost"}
_CONNECT_KEYS = {"host", "port", "user", "password", "database", "ssl"}
_REFUSED = {"AG001": "IDN-078", "AG077": "IDN-077", "AG079": "IDN-079"}
_WORDS = frozenset({"store_rolled_back", "grant_expired", "grant_raced", "grant_unknown", "grant_other", "schedule_raced",
                    "schedule_unknown", "schedule_off", "schedule_other", "slot_not_due", "slot_used",
                    "slot_before_restore", "confirmation_ended", "grant_stopped", "agent_killed", "agent_restored",
                    "schedule_stopped", "release_stale", "run_open", "run_unknown"})
# $1 its role, $2 the schema. A login that can do more than run the functions of its role is a mistake of the deployment.
_TOO_MUCH = """SELECT NOT pg_has_role($1::name, 'MEMBER')
    OR EXISTS (SELECT FROM pg_roles r WHERE r.rolname IN (current_user, $1::name)
        AND (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole OR r.rolcreatedb OR r.rolreplication))
    OR EXISTS (SELECT FROM pg_roles r WHERE r.rolname NOT IN (current_user, $1::name) AND pg_has_role(r.oid, 'MEMBER'))
    OR EXISTS (SELECT FROM pg_class c WHERE c.relnamespace = $2::text::regnamespace AND c.relkind = 'r'
        AND (has_any_column_privilege(c.oid, 'SELECT, INSERT, UPDATE, REFERENCES')
             OR has_table_privilege(c.oid, 'DELETE, TRUNCATE, TRIGGER')))"""
_TOO_MUCH_TO_RUN = """
    OR EXISTS (SELECT FROM pg_proc p WHERE p.pronamespace = $2::text::regnamespace
        AND has_function_privilege(p.oid, 'EXECUTE') AND NOT has_function_privilege($1::name, p.oid, 'EXECUTE'))"""


def _down(reason: str) -> IdentityError:
    return IdentityError("IDN-078", reason)


class AgentDatabase:
    """A few connections of one login on an event loop of their own, so that any thread may call and every call ends.
    `connect_args()` gives host, port, user, password, database and ssl for each new connection."""

    def __init__(self, role: str, connect_args: Callable[[], Mapping], *, limit_s: float, region: Optional[str] = None,
                 connections: int = 8):
        self._role, self._schema, self._connect_args = role, "agents" if region else "agents_witness", connect_args
        self._region, self._limit, self._size = region, limit_s, connections
        self._lock, self._loop, self._pid, self._pool, self._closed = threading.Lock(), None, 0, None, False

    def call(self, function: str, *args, select: str = "x.*") -> list:
        marks = ", ".join(f"${i + 1}" for i in range(len(args)))
        sql = f"SELECT {select} FROM {self._schema}.{function}({marks}) AS x"  # names from this file only
        with self._lock:
            if self._closed or (self._loop is not None and self._pid != os.getpid()):
                raise _down("store_closed")
            if self._loop is None:
                self._loop, self._pid = asyncio.new_event_loop(), os.getpid()
                threading.Thread(target=self._loop.run_forever, name="agent-store", daemon=True).start()
        future = asyncio.run_coroutine_threadsafe(self._once(sql, args), self._loop)
        try:
            return future.result(self._limit + MARGIN_S)  # the loop's own limit comes first
        except Exception as exc:
            future.cancel()
            state, word = getattr(exc, "sqlstate", None), getattr(exc, "message", None)
            if state in _REFUSED and word in _WORDS:
                if state == "AG001":
                    log.error("an agent store is an older copy than its witness: company %s is refused", args[0])
                raise IdentityError(_REFUSED[state], word) from None
            log.warning("agent store call failed: call=%s error=%s/%s", function, type(exc).__name__, state)
            raise _down("store") from None  # the driver's text can hold a row's values

    async def _once(self, sql, args):
        async with asyncio.timeout(self._limit):
            pool = self._pool
            if pool is None:
                import asyncpg

                pool = self._pool = await asyncpg.create_pool(min_size=0, max_size=self._size, connect=self._connect)
            conn = await pool.acquire()
            try:
                return await conn.fetch(sql, *args)
            except BaseException as exc:
                if getattr(exc, "sqlstate", None) not in _REFUSED:
                    conn.terminate()  # its state is unknown
                raise
            finally:
                await pool.release(conn)

    async def _connect(self, *_, **pool):
        """Everything is explicit, so that no environment variable or password file can point the store elsewhere."""
        import asyncpg

        given = {"port": 5432, "ssl": False, **await asyncio.to_thread(self._connect_args)}
        if set(given) != _CONNECT_KEYS or not all(given[k] for k in ("host", "user", "password", "database")):
            raise ValueError("connection settings")
        tls = given["ssl"]
        if given["host"] not in _LOOPBACK and not (isinstance(tls, ssl.SSLContext) and tls.check_hostname
                                                   and tls.verify_mode == ssl.CERT_REQUIRED):
            raise ValueError("a remote store needs TLS with a verified server name")
        wait = str(max(1, int(self._limit * 900)))  # below our own limit, so that the server gives up first
        conn = await asyncpg.connect(**given, **pool, server_settings={
            "application_name": "identity-agents", "statement_timeout": wait, "lock_timeout": wait,
            "synchronous_commit": "on", "default_transaction_isolation": "read committed"})
        try:
            if await conn.fetchval(_TOO_MUCH + _TOO_MUCH_TO_RUN, self._role, self._schema) is not False:
                raise ValueError("the login may do more than its role")
            if self._region is not None and await conn.fetchval("SELECT agents.region()") != self._region:
                raise ValueError("another region's database")
        except BaseException:
            conn.terminate()
            raise
        return conn

    def close(self) -> None:
        with self._lock:
            if not self._closed and self._loop is not None and self._pid == os.getpid():
                self._loop.call_soon_threadsafe(lambda: (self._pool and self._pool.terminate(), self._loop.stop()))
            self._closed = True


class PostgresWitness:
    """In production a small database on another server of the same region, with backups of its own: a restore of the
    store must not take the witness along."""

    def __init__(self, db: AgentDatabase, region: str):
        self._db, self._region = db, region

    def read(self, tenant_id: str) -> int:
        return self._db.call("read", self._region, tenant_id, select="x")[0][0]

    def raise_to(self, tenant_id: str, n: int) -> None:
        self._db.call("raise_to", self._region, tenant_id, n)

    def companies(self) -> dict:
        return dict(self._db.call("companies", self._region))


class PostgresAgentStore:
    """`AgentStore` for one region. `tenant_region` is the company registry's lookup, never a value from a request."""

    def __init__(self, *, region: str, witness: PostgresWitness, tenant_region: Callable[[str], Optional[str]],
                 runtime: AgentDatabase, control: AgentDatabase, identity: AgentDatabase):
        self._region, self._witness, self._region_of = region, witness, tenant_region
        self._runtime, self._control, self._identity = runtime, control, identity

    def _ask(self, db: AgentDatabase, function: str, tenant_id: str, *args, select: str = "x.*") -> list:
        try:
            region = self._region_of(tenant_id)
        except Exception:
            region = None
        if region != self._region:
            raise _down("other_region")  # before any id is sent there
        return db.call(function, tenant_id, self._witness.read(tenant_id), *args, select=select)

    def _write(self, db: AgentDatabase, function: str, tenant_id: str, *args, select: str = "x AS head"):
        row = self._ask(db, function, tenant_id, *args, select=select)[0]
        self._witness.raise_to(tenant_id, row["head"])  # committed by now; a failure here reports no success
        return row

    def behind(self) -> tuple:
        """The companies whose rows are an older copy, or are missing. For the start of the process and a regular check. It
        also raises the witness for a company that is ahead of it: a write was saved there and the witness did not hear."""
        seen = self._witness.companies()  # first, so that a write meanwhile is no alarm
        here = dict(self._identity.call("heads"))
        for tenant_id, n in here.items():
            if n > seen.get(tenant_id, 0):
                try:
                    self._witness.raise_to(tenant_id, n)
                except IdentityError as exc:  # the next check tries again; what is behind is still reported
                    log.error("the witness did not hear of the writes of company %s: %s", tenant_id, exc.reason)
        return tuple(sorted(t for t, n in seen.items() if here.get(t, 0) < n))

    def get_grant(self, tenant_id, grant_id):
        return _first(self._ask(self._identity, "grant_of", tenant_id, grant_id, None), AgentGrant)

    def grant_of_agent(self, tenant_id, agent_id):
        return _first(self._ask(self._identity, "grant_of", tenant_id, None, agent_id), AgentGrant)

    def stop_of_agent(self, tenant_id, agent_id):
        return _first(self._ask(self._identity, "stop_of", tenant_id, agent_id), AgentStop)

    def put_grant(self, grant, *, release=None):
        check_terms(grant.terms)
        check_release(release)
        self._write(self._identity, "put_grant", grant.tenant_id, grant.grant_id, grant.agent_id, grant.owner_id,
                    grant.version, grant.max_data_class, grant.expires_at, grant.terms, release)

    def stop_grant(self, tenant_id, grant_id, state):
        if state not in STOPPED:
            raise IdentityError("IDN-051")
        self._write(self._control, "stop_grant", tenant_id, grant_id, state)

    def get_schedule(self, tenant_id, schedule_id):
        return _first(self._ask(self._identity, "schedule_of", tenant_id, schedule_id), ConfirmedSchedule)

    def confirm_schedule(self, schedule, *, release=None):
        check_release(release)
        s = schedule
        self._write(self._identity, "confirm_schedule", s.tenant_id, s.schedule_id, s.version, s.owner_id, s.agent_id,
                    s.grant_id, s.grant_version, s.start_at, s.cadence_s, s.window_s, s.session_version,
                    release)

    def stop_schedule(self, tenant_id, schedule_id, *, by_owner=False):
        self._write(self._control, "stop_schedule", tenant_id, schedule_id, by_owner)

    def start_scheduled(self, tenant_id, schedule_id, version, slot, session_version):
        return _run(self._write(self._runtime, "start_scheduled", tenant_id, schedule_id, version, slot, session_version,
                                select="x.head, (x.run).*"))

    def get_run(self, tenant_id, run_id):
        rows = self._ask(self._identity, "run_of", tenant_id, run_id)
        return _run(rows[0]) if rows else None

    def claim_mint(self, tenant_id, run_id, version):
        return self._ask(self._identity, "claim_mint", tenant_id, run_id, version, select="x")[0][0]

    def end_run(self, tenant_id, run_id, why, *, control=False):
        if why not in ENDS:
            raise IdentityError("IDN-051")
        db, function = (self._control, "end_any_run") if control else (self._runtime, "end_own_run")
        return self._write(db, function, tenant_id, run_id, why, select="x.*")["ended"]

    def sweep(self):
        """Company by company, so that one which cannot be swept does not stop the others; it is logged, and tried again.
        Each company takes as long as one write, so this belongs in a job of its own, not in a request."""
        gone = []
        for (tenant_id,) in self._control.call("stale_companies", select="x"):
            try:
                gone += [(tenant_id, r) for r in self._write(self._control, "sweep_company", tenant_id, select="x.*")["runs"]]
            except IdentityError as exc:
                log.error("the agent runs of company %s were not swept: %s", tenant_id, exc.reason)
        return tuple(gone)


def _first(rows, kind):
    return kind(**dict(rows[0])) if rows else None


_RUN = ("tenant_id", "run_id", "runtime_id", "agent_id", "grant_id", "grant_version", "on_behalf_of",
        "obo_session_version", "thread_id", "started_at", "version", "session_id", "schedule_id")


def _run(row) -> AgentRun:
    return AgentRun(**{k: row[k] for k in _RUN}, status=RunStatus(row["status"]))
