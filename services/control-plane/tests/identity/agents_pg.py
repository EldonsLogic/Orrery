"""Two throwaway databases, the agent store and its witness, for the tests of PLT-056. The server comes from AGENTS_PG_PORT and
AGENTS_PG_PASSWORD (its `postgres` administrator, on this machine). Use an empty, disposable server only: databases and
roles are made on it. Without one the tests are skipped; REQUIRE_PG_TESTS=1 (CI) makes that an error."""
import asyncio
import os
import secrets
import socket
import threading
from pathlib import Path

from identity.agent_pg import STORE_S, WITNESS_S, AgentDatabase, PostgresAgentStore, PostgresWitness

MIGRATIONS = Path(__file__).resolve().parents[2] / "identity" / "migrations"
ROLES = {"runtime": "agents_runtime", "other_runtime": "agents_runtime", "control": "agents_control",
         "identity": "agents_identity", "witness": "agents_witness_writer"}
ACCOUNTS = {"runtime": "svc-runtime", "other_runtime": "svc-older"}


def missing():
    try:
        import asyncpg  # noqa: F401
    except ImportError:
        return "asyncpg is not installed (services/control-plane/requirements.txt)"
    if not os.environ.get("AGENTS_PG_PORT") or not os.environ.get("AGENTS_PG_PASSWORD"):
        return "no PostgreSQL server: set AGENTS_PG_PORT and AGENTS_PG_PASSWORD"
    return None


def skip_or_fail():
    reason = missing()
    if reason and os.environ.get("REQUIRE_PG_TESTS") == "1":
        raise RuntimeError(f"REQUIRE_PG_TESTS=1, but {reason}")
    return reason


class PgAgents:
    """`without`: pairs of a text of 0001_agents.sql and what stands there instead, to show what a rule is good for."""

    def __init__(self, without=()):
        self._without = without
        self.port, self.password = int(os.environ["AGENTS_PG_PORT"]), secrets.token_hex(16)
        self.name = f"plt056_{secrets.token_hex(6)}"
        self.side = self.name + "_w"
        self._open = []
        for database, script in ((self.name, "0001_agents.sql"), (self.side, "0001_witness.sql")):
            self.admin(f"CREATE DATABASE {database}", database="postgres")
            self.script(script, database)
        self.admin("INSERT INTO agents.store (region) VALUES ('r1')")
        for who, role in ROLES.items():
            self.admin(f"CREATE ROLE {self.name}_{who} LOGIN PASSWORD '{self.password}' IN ROLE {role}")
            self.admin(f"GRANT CONNECT ON DATABASE {self.side if who == 'witness' else self.name} TO {self.name}_{who}")
        for who, account in ACCOUNTS.items():
            self.admin("INSERT INTO agents.runtime_login VALUES ($1, $2)", f"{self.name}_{who}", account)

    def run(self, sql, *args, database=None, user="postgres", password=None, script=False):
        async def ask():
            import asyncpg

            conn = await asyncpg.connect(host="127.0.0.1", port=self.port, user=user, ssl=False,
                                         password=password or os.environ["AGENTS_PG_PASSWORD"],
                                         database=database or self.name)
            try:
                return await conn.execute(sql) if script else await conn.fetch(sql, *args)
            finally:
                await conn.close()
        return asyncio.run(ask())

    admin = run

    def script(self, name, database=None):
        text = (MIGRATIONS / name).read_text(encoding="utf-8")
        for old, new in self._without if name == "0001_agents.sql" else ():
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        self.run(text, database=database, script=True)

    def as_owner(self, sql, tenant_id=None):
        """As the owner of the tables, whom the functions run as."""
        async def ask():
            import asyncpg

            conn = await asyncpg.connect(host="127.0.0.1", port=self.port, user="postgres", ssl=False, database=self.name,
                                         password=os.environ["AGENTS_PG_PASSWORD"])
            try:
                async with conn.transaction():
                    await conn.execute("SET LOCAL ROLE agents_owner")
                    if tenant_id is not None:
                        await conn.execute("SELECT set_config('agents.tenant', $1, true)", tenant_id)
                    return await conn.fetch(sql)
            finally:
                await conn.close()
        return asyncio.run(ask())

    def as_login(self, who, sql, *args):
        return self.run(sql, *args, user=f"{self.name}_{who}", password=self.password)

    def past_the_triggers(self, sql):
        """What no login can do: changes a row as a disk or an administrator could."""
        self.run(f"SET session_replication_role = replica; {sql}", script=True)

    def login(self, who, port=None, **changes):
        return {"host": "127.0.0.1", "port": port or self.port, "user": f"{self.name}_{who}", "password": self.password,
                "database": self.side if who == "witness" else self.name, "ssl": False, **changes}

    def database(self, who, *, role=None, port=None, limit_s=10.0, region="r1", **changes):
        # A slow test machine must not look like a store that is down: the real limits have a test of their own.
        db = AgentDatabase(role or ROLES[who], lambda: self.login(who, port, **changes), limit_s=limit_s,
                           region=None if who == "witness" else region)
        self._open.append(db)
        return db

    def store(self, *, runtime="runtime", ports=None, real_limits=False, tenant_region=lambda tenant: "r1"):
        ports = ports or {}
        limits = {"witness": WITNESS_S} if real_limits else {}

        def db(who):
            return self.database(who, port=ports.get(who),
                                 limit_s=limits.get(who, STORE_S) if real_limits else 10.0)
        return PostgresAgentStore(region="r1", witness=PostgresWitness(db("witness"), "r1"), tenant_region=tenant_region,
                                  runtime=db(runtime), control=db("control"), identity=db("identity"))

    def copy(self):
        """A backup of the store as it is now, as a database of its own."""
        self.close_stores()
        self.admin(f"DROP DATABASE IF EXISTS {self.name}_old", database="postgres")
        self.admin(f"CREATE DATABASE {self.name}_old TEMPLATE {self.name}", database="postgres")

    def restore(self):
        """The backup in place of the store. The witness is on another server, so it stays as it was."""
        self.close_stores()
        self.admin(f"DROP DATABASE {self.name} WITH (FORCE)", database="postgres")
        self.admin(f"ALTER DATABASE {self.name}_old RENAME TO {self.name}", database="postgres")
        for who in ROLES:
            if who != "witness":
                self.admin(f"GRANT CONNECT ON DATABASE {self.name} TO {self.name}_{who}")

    def reopen(self, store, tenant_id):
        """As after a restore that lost one write of this company, without making the copy."""
        self.admin("SELECT agents.reopen_company($1, (SELECT h.n + 1 FROM agents.company_head h WHERE h.tenant_id = $1))", tenant_id)

    def empty(self):
        self.admin("TRUNCATE agents.company_head, agents.agent_hold, agents.agent_grant, agents.confirmed_schedule, agents.agent_run")
        self.admin("TRUNCATE agents_witness.seen", database=self.side)

    def close_stores(self):
        while self._open:
            self._open.pop().close()

    def drop(self):
        self.close_stores()
        for database in (self.name, self.side):
            self.admin(f"DROP DATABASE {database} WITH (FORCE)", database="postgres")
        for who in ROLES:
            self.admin(f"DROP ROLE {self.name}_{who}", database="postgres")


def store_in_a_process(logins):
    """For a worker process: `logins` is `login()` of each of the four."""
    def db(who):
        return AgentDatabase(ROLES[who], lambda: logins[who], limit_s=10.0, region=None if who == "witness" else "r1")
    return PostgresAgentStore(region="r1", witness=PostgresWitness(db("witness"), "r1"), tenant_region=lambda tenant: "r1",
                              runtime=db("runtime"), control=db("control"), identity=db("identity"))


class Proxy:
    """Stands in front of the server. `hole`: nothing passes any more, and nothing is closed. `cut`: connections are lost
    instead of passing the next message on."""

    def __init__(self, port):
        self._target, self.hole, self.cut = ("127.0.0.1", port), False, False
        self._server = socket.create_server(("127.0.0.1", 0))
        self.port = self._server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                client, _ = self._server.accept()
            except OSError:
                return
            server = socket.create_connection(self._target)
            for src, dst in ((client, server), (server, client)):
                threading.Thread(target=self._pump, args=(src, dst), daemon=True).start()

    def _pump(self, src, dst):
        try:
            while data := src.recv(65536):
                if self.cut:
                    break
                if not self.hole:
                    dst.sendall(data)
        except OSError:
            pass
        for s in (src, dst):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def close(self):
        self._server.close()
