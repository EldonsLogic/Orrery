"""Helpers of the PLT-011 PostgreSQL tests: a throwaway database, a TCP proxy that loses connections on purpose, and a
worker that the tests run as separate gateway processes (`python plt_011_pg.py <job>`).

The server comes from BUDGET_PG_HOST, BUDGET_PG_PORT and BUDGET_PG_PASSWORD (its `postgres` administrator). Use an
empty, disposable server only: the tests create databases and roles on it.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time

GATEWAY_PARENT = Path(__file__).resolve().parents[2]
if str(GATEWAY_PARENT) not in sys.path:
    sys.path.insert(0, str(GATEWAY_PARENT))

from gateway import Attribution, BudgetLayer, BudgetPolicy, BudgetRefusedError, PostgresBudgetStore  # noqa: E402
from gateway.budget_store import Spend, TenantLatched, UnsettledCharge, new_op_id  # noqa: E402

def estimate_event(hold, input_tokens: int | None = None) -> dict:
    """The usage event a mark keeps for a crash charge of `hold` (migration 0010): the hold's estimate, marked."""
    from gateway.ulid import UlidGenerator

    inp = hold.tokens // 2 if input_tokens is None else input_tokens
    return {"event_id": UlidGenerator().generate(), "type": "meter.ai_usage", "schema_version": 1,
            "occurred_at": "2027-01-01T00:00:00.000Z", "recorded_at": "2027-01-01T00:00:00.000Z",
            "tenant_id": hold.tenant_id, "actor": {"kind": "user", "id": "u_1", "role_ids": [], "on_behalf_of": None},
            "source": {"service": "gateway"}, "correlation_id": "corr_1", "causation_id": None, "subject": None,
            "data": {"model_id": "model_mid", "tier": "mid", "input_tokens": inp, "output_tokens": hold.tokens - inp,
                     "cached_tokens": 0, "cost_micro_usd": hold.cost_micro_usd, "purpose": "chat", "agent_id": None,
                     "estimate": True, "hold_id": hold.hold_id},
            "data_class": "operational", "trace": {"model_id": "model_mid"}}


def mark(store, hold, tenant: str | None = None) -> None:
    """Mark `hold` sent with the event its crash charge owes, as the router does."""
    store.mark_sent(hold.hold_id, tenant_id=tenant or hold.tenant_id, event=estimate_event(hold))


V10_CHECK = "\n        OR to_regprocedure('gateway_budget.mark_sent_owing(text, text, text, jsonb)') IS NULL"


def _mark_v9(self, hold_id: str, *, tenant_id: str, event=None) -> None:
    """`mark_sent` as a gateway of version 9 ran it (migration 0002's function, no event kept)."""
    from gateway.budget_store import HoldNotFound

    self._check_tenant(tenant_id)
    row = self._one("mark", "SELECT * FROM gateway_budget.mark_sent($1, $2, $3)", (hold_id, tenant_id),
                    self._deadline_s)
    if not row["marked"]:
        raise HoldNotFound("hold is unknown, already ended, or not this tenant's")


@contextlib.contextmanager
def version_9():
    """This gateway as version 9 was: its role check and its mark, without the event of migration 0010."""
    from unittest import mock
    from gateway import budget_postgres

    check = budget_postgres._ROLE_CHECK
    assert V10_CHECK in check and "'mark_sent_owing'" in check
    with mock.patch.object(budget_postgres, "_ROLE_CHECK",
                           check.replace(V10_CHECK, "").replace("'mark_sent_owing'", "'mark_sent'")), \
            mock.patch.object(PostgresBudgetStore, "mark_sent", _mark_v9):
        yield


MIGRATIONS = sorted((GATEWAY_PARENT / "gateway" / "migrations").glob("[0-9][0-9][0-9][0-9]_*.sql"))
TABLES = ("layer", "platform_overrun", "hold", "hold_layer", "attribution", "unsettled", "owed")


def missing() -> str | None:
    """Why the PostgreSQL tests cannot run here, or None."""
    try:
        import asyncpg  # noqa: F401
    except ImportError:
        return "asyncpg is not installed (pip install -r services/gateway/requirements.txt)"
    if not os.environ.get("BUDGET_PG_PORT") or not os.environ.get("BUDGET_PG_PASSWORD"):
        return "no PostgreSQL server: set BUDGET_PG_PORT and BUDGET_PG_PASSWORD (services/gateway/README.md)"
    return None


def region_of(tenant_id: str) -> str:
    return "r1"


def layer(kind: str, layer_id: str, cost: int | None = None, tokens: int | None = None) -> BudgetLayer:
    return BudgetLayer(kind, layer_id, BudgetPolicy(max_cost_micro_usd=cost, max_total_tokens=tokens))


class Database:
    """One migrated database stamped `r1`, with a gateway login of its own and a random password."""

    def __init__(self) -> None:
        self.host = os.environ.get("BUDGET_PG_HOST", "127.0.0.1")
        self.port = int(os.environ["BUDGET_PG_PORT"])
        self.name = f"plt011_{secrets.token_hex(6)}"
        self.user, self.password = f"{self.name}_gw", secrets.token_hex(16)
        self.admin(f"CREATE DATABASE {self.name}", database="postgres")
        for migration in MIGRATIONS:
            self.admin(migration.read_text(encoding="utf-8"), script=True)
        self.admin("INSERT INTO gateway_budget.store_region (region) VALUES ('r1')")
        self.admin(f"CREATE ROLE {self.user} LOGIN PASSWORD '{self.password}' IN ROLE gateway_budget_runtime")
        self.admin(f"GRANT CONNECT ON DATABASE {self.name} TO {self.user}")

    async def connect(self, database: str | None = None):
        import asyncpg

        return await asyncpg.connect(host=self.host, port=self.port, user="postgres", ssl=False,
                                     password=os.environ["BUDGET_PG_PASSWORD"], database=database or self.name)

    def admin(self, sql: str, *args, database: str | None = None, script: bool = False) -> list:
        async def run() -> list:
            conn = await self.connect(database)
            try:
                return await conn.execute(sql) if script else await conn.fetch(sql, *args)
            finally:
                await conn.close()
        return asyncio.run(run())

    def login(self, port: int | None = None) -> dict:
        return {"host": self.host, "port": port or self.port, "user": self.user, "password": self.password,
                "database": self.name}

    def store(self, port: int | None = None, **kw) -> PostgresBudgetStore:
        args = {"region": "r1", "connect_args": lambda: self.login(port), "tenant_region": region_of,
                "default_ttl_s": 600, **kw}
        return PostgresBudgetStore(**args)

    def reset(self) -> None:
        self.admin(f"TRUNCATE {', '.join(f'gateway_budget.{t}' for t in TABLES)}")

    def advance(self, seconds: float) -> None:
        """Let time pass for every stored hold: the functions read the database clock and take no test clock."""
        for table, columns in (("hold", ("expires_at", "ended_at")), ("hold_layer", ("expires_at",)),
                               ("owed", ("owed_at", "leased_until"))):
            moves = ", ".join(f"{c} = {c} - make_interval(secs => $1)" for c in columns)
            self.admin(f"UPDATE gateway_budget.{table} SET {moves}", float(seconds))

    def totals(self, kind: str, owner: str = "", layer_id: str = "platform") -> tuple[list[int], list[int]]:
        (row,) = self.admin(
            """SELECT coalesce(sum(spent_cost), 0)::bigint, coalesce(sum(spent_tokens), 0)::bigint,
                 (SELECT coalesce(sum(cost), 0)::bigint FROM gateway_budget.hold_layer h WHERE h.kind = $1
                    AND h.owner_id = $2 AND h.layer_id = $3 AND h.expires_at > now()),
                 (SELECT coalesce(sum(tokens), 0)::bigint FROM gateway_budget.hold_layer h WHERE h.kind = $1
                    AND h.owner_id = $2 AND h.layer_id = $3 AND h.expires_at > now())
               FROM gateway_budget.layer WHERE kind = $1 AND owner_id = $2 AND layer_id = $3""", kind, owner, layer_id)
        return [row[0], row[1]], [row[2], row[3]]

    def count(self, where: str) -> int:
        return self.admin(f"SELECT count(*) FROM gateway_budget.hold WHERE {where}")[0][0]

    def unsettled(self, where: str = "charge_due OR event_due") -> int:
        return self.admin(f"SELECT count(*) FROM gateway_budget.unsettled WHERE {where}")[0][0]

    def wait_for(self, what: str, sql: str) -> None:
        """Wait for a state of the server itself, with a limit that only a broken test reaches."""
        end = time.monotonic() + 20
        while not self.admin(sql, self.name)[0][0]:
            if time.monotonic() > end:
                raise AssertionError(f"never happened: {what}")
            time.sleep(0.02)

    def wait_blocked(self, n: int = 1) -> None:
        self.wait_for("a gateway waits for a lock", f"SELECT count(*) >= {n} FROM pg_stat_activity WHERE datname = $1 "
                      "AND application_name = 'gateway_budget' AND wait_event_type = 'Lock'")

    def wait_quiet(self) -> None:
        self.wait_for("no gateway statement runs", "SELECT count(*) = 0 FROM pg_stat_activity WHERE datname = $1 "
                      "AND application_name = 'gateway_budget' AND state <> 'idle'")

    def lock(self, kind: str) -> "LayerLock":
        return LayerLock(self, kind)

    def worker(self, job: str, **kw) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, __file__, json.dumps({"job": job, "login": self.login(), **kw})],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def drop(self) -> None:
        self.admin(f"DROP DATABASE {self.name} WITH (FORCE)", database="postgres")
        self.admin(f"DROP ROLE {self.user}", database="postgres")


class LayerLock:
    """Another transaction holding one layer row, to stop a gateway statement in the middle."""

    def __init__(self, db: Database, kind: str, sql: str | None = None) -> None:
        self._db = db
        self._sql = sql or f"SELECT FROM gateway_budget.layer WHERE kind = '{kind}' FOR UPDATE"
        self._loop = asyncio.new_event_loop()

    def __enter__(self) -> "LayerLock":
        self._conn = self._loop.run_until_complete(self._db.connect())
        self._loop.run_until_complete(self._conn.execute(f"BEGIN; {self._sql}"))
        return self

    def __exit__(self, *exc) -> None:
        self._loop.run_until_complete(self._conn.close())
        self._loop.close()


class Proxy:
    """TCP proxy in front of the server. `fault` applies once, to the next statement execution:
    `before` loses the connection before the server sees it, `after` once the server has committed and answered, and
    `stall` stops passing data without closing anything."""

    _EXECUTE = b"E\x00\x00\x00\x09\x00"  # protocol message: execute the unnamed portal
    _READY = b"Z\x00\x00\x00\x05"  # the server finished, so the statement's transaction is committed

    def __init__(self, db: Database) -> None:
        self._target = (db.host, db.port)
        self.fault: str | None = None
        self.fired = 0
        self._open: list[socket.socket] = []
        self._server = socket.create_server(("127.0.0.1", 0))
        self.port = self._server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self._server.accept()
            except OSError:
                return
            server = socket.create_connection(self._target)
            self._open += [client, server]
            state = {"drop_reply": False, "stalled": False}
            for src, dst, up in ((client, server, True), (server, client, False)):
                threading.Thread(target=self._pump, args=(src, dst, up, state), daemon=True).start()

    def _pump(self, src: socket.socket, dst: socket.socket, up: bool, state: dict) -> None:
        try:
            while data := src.recv(65536):
                if up and self.fault and self._EXECUTE in data:
                    fault, self.fault = self.fault, None
                    self.fired += 1
                    if fault == "before":
                        break
                    state["drop_reply" if fault == "after" else "stalled"] = True
                if state["stalled"]:
                    continue
                if not up and state["drop_reply"]:
                    if self._READY in data:
                        break
                    continue
                dst.sendall(data)
        except OSError:
            pass
        for sock in (src, dst):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def cut(self) -> None:
        """The database goes away for good: no new connection, and every open one is lost."""
        self.close()
        for sock in self._open:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def close(self) -> None:
        if self._server.fileno() >= 0:
            try:  # wakes the accept call, which would keep the port open (Linux); macOS raises here, and needs none
                self._server.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self._server.close()


def _work(spec: dict) -> None:
    login = {**spec["login"], "port": spec.get("port", spec["login"]["port"])}  # a test proxy, if given
    wait = spec.get("wait", 30)
    store = PostgresBudgetStore(region="r1", connect_args=lambda: login, tenant_region=region_of, default_ttl_s=600,
                                deadline_s=wait, settle_deadline_s=wait, attempt_timeout_s=min(10, wait / 2))

    def say(word: object) -> None:
        print(word, flush=True)

    tenant = spec.get("tenant", "t_a")
    layers = tuple(layer(*item) for item in spec["layers"])
    store.headroom(tenant, layers)  # connected before the job starts
    say("ready")
    sys.stdin.readline()
    who = Attribution("ag", "gr")
    if spec["job"] == "reserve_many":
        won = 0
        for _ in range(spec["n"]):
            try:
                store.reserve(tenant, layers, cost_micro_usd=10, tokens=1, attribution=who, ttl_s=600)
                won += 1
            except BudgetRefusedError:
                pass
        say(won)
    elif spec["job"] == "spend_many":  # reserve, then commit, overrun or release
        spent = 0
        for i in range(spec["n"]):
            hold = store.reserve(tenant, layers, cost_micro_usd=10, tokens=1, attribution=who, ttl_s=600)
            if i % 4 == 3:
                store.release(hold.hold_id, tenant_id=tenant)
            else:
                cost = 10 + (i % 4)
                store.commit(hold.hold_id, tenant_id=tenant, cost_micro_usd=cost, tokens=1)
                spent += cost
        say(spent)
    elif spec["job"] == "one_call":  # the parent kills this process at a chosen step
        hold = store.reserve(tenant, layers, cost_micro_usd=10, tokens=1, attribution=who, ttl_s=600)
        say("reserved")
        for step in spec.get("steps", [spec.get("end")]):
            sys.stdin.readline()
            if step == "mark":
                mark(store, hold, tenant)
                say("marked")
                continue
            if step == "commit":
                store.commit(hold.hold_id, tenant_id=tenant, cost_micro_usd=spec.get("cost", 10), tokens=1)
            else:
                store.release(hold.hold_id, tenant_id=tenant)
            say("ended")
        sys.stdin.readline()
    elif spec["job"] == "record":  # writes an owed usage event down, then waits to be killed
        store.record_unsettled(UnsettledCharge(spec["charge_id"], tenant, None, 5, 1, layers=layers,
                                               charge_due=False, event_due=True))
        say("recorded")
        sys.stdin.readline()
    elif spec["job"] == "reserve_once":
        try:
            store.reserve(tenant, layers, cost_micro_usd=1, tokens=1, attribution=who, ttl_s=600)
            say("held")
        except TenantLatched:
            say("latched")
    elif spec["job"] == "settle":
        say(len(store.settle_unsettled(tenant)))
    elif spec["job"] == "commit_owing":  # commits a sent hold above its estimate with its event, killed before the ack
        hold = store.reserve(tenant, layers, cost_micro_usd=10, tokens=1, attribution=who, ttl_s=600)
        mark(store, hold, tenant)
        event = {"event_id": spec["event_id"], "tenant_id": tenant, "type": "meter.ai_usage"}
        store.commit(hold.hold_id, tenant_id=tenant, cost_micro_usd=15, tokens=1, event=event, owed_by="op_w")
        say(hold.hold_id)
        sys.stdin.readline()
    elif spec["job"] == "deliver":  # claims what is owed, "sends" it to stdout, then acknowledges unless told not to
        claim = new_op_id()
        items = store.claim_owed(tenant, claim=claim, limit=spec.get("limit", 100))
        say("claimed")
        sys.stdin.readline()  # killed here: claimed, nothing sent
        say(json.dumps(sorted([i.owed_id, i.kind, (i.event or {}).get("event_id")] for i in items)))
        sys.stdin.readline()
        if spec.get("ack", True):
            say(store.ack_owed(tenant, claim, tuple(i.key for i in items)))
    elif spec["job"] == "outage":  # a sent call and a charge without a hold, both failing while the database is out
        hold = store.reserve(tenant, layers, cost_micro_usd=40, tokens=1, attribution=who, ttl_s=600)
        mark(store, hold, tenant)
        say("marked")
        sys.stdin.readline()  # the parent cuts the database off here
        for charge in (UnsettledCharge(new_op_id(), tenant, hold.hold_id, 50, 1, Spend(40, 1), attribution=who),
                       UnsettledCharge(new_op_id(), tenant, None, 7, 1, layers=layers, attribution=who)):
            try:
                if charge.hold_id:
                    store.commit(hold.hold_id, tenant_id=tenant, cost_micro_usd=50, tokens=1, op_id=charge.charge_id)
                else:
                    store.charge_unreserved(tenant, layers, cost_micro_usd=7, tokens=1, attribution=who,
                                            op_id=charge.charge_id)
            except Exception:
                store.record_unsettled(charge)
        say(len(store._pending))
        sys.stdin.readline()


if __name__ == "__main__":
    _work(json.loads(sys.argv[1]))
