"""A throwaway database for the tests of the PostgreSQL stores (OPR-015). The server comes from CHANNELS_PG_HOST,
CHANNELS_PG_PORT and CHANNELS_PG_PASSWORD (its `postgres` administrator). Use an empty, disposable server only: the
tests create databases and roles on it. Without one they are skipped; REQUIRE_PG_TESTS=1 (CI) makes that an error."""
import asyncio
import os
import secrets
from pathlib import Path

from channels import AddressVault, ChannelDatabase, postgres_stores
from fakes import XorBox

MIGRATION = Path(__file__).resolve().parents[2] / "channels" / "migrations" / "0001_channels.sql"
KEY = b"k" * 32


def missing():
    try:
        import asyncpg  # noqa: F401
    except ImportError:
        return "asyncpg is not installed (services/operate/requirements.txt)"
    if not os.environ.get("CHANNELS_PG_PORT") or not os.environ.get("CHANNELS_PG_PASSWORD"):
        return "no PostgreSQL server: set CHANNELS_PG_PORT and CHANNELS_PG_PASSWORD"
    return None


class PgDatabase:
    def __init__(self):
        self.host = os.environ.get("CHANNELS_PG_HOST", "127.0.0.1")
        self.port = int(os.environ["CHANNELS_PG_PORT"])
        self.name = f"opr015_{secrets.token_hex(6)}"
        self.user, self.password = f"{self.name}_app", secrets.token_hex(16)
        self.admin(f"CREATE DATABASE {self.name}", database="postgres")
        self.admin(MIGRATION.read_text(encoding="utf-8"), script=True)
        self.admin("INSERT INTO channels.store (region) VALUES ('r1')")
        self.admin(f"CREATE ROLE {self.user} LOGIN PASSWORD '{self.password}' IN ROLE channels_runtime")
        self.admin(f"GRANT CONNECT ON DATABASE {self.name} TO {self.user}")
        self._open = []

    def admin(self, sql, *args, database=None, script=False, user="postgres", password=None):
        async def run():
            import asyncpg

            conn = await asyncpg.connect(host=self.host, port=self.port, user=user, ssl=False,
                                         password=password or os.environ["CHANNELS_PG_PASSWORD"],
                                         database=database or self.name)
            try:
                return await conn.execute(sql) if script else await conn.fetch(sql, *args)
            finally:
                await conn.close()
        return asyncio.run(run())

    def login(self, **changes):
        return {"host": self.host, "port": self.port, "user": self.user, "password": self.password,
                "database": self.name, "ssl": False, **changes}

    def admin_login(self):
        return self.login(user="postgres", password=os.environ["CHANNELS_PG_PASSWORD"])

    def connect(self, region="r1", connect_args=None, **kw):
        # A slow test machine must not look like a store that is down.
        db = ChannelDatabase(region=region, connect_args=connect_args or self.login, **{"attempt_seconds": 10, **kw})
        self._open.append(db)
        return db

    def stores(self, clock, tenant_region=lambda tenant: "r1", **kw):
        return postgres_stores(self.connect(**kw), tenant_region=tenant_region, vault=AddressVault(XorBox(), KEY),
                               clock=clock)

    def empty(self):
        self.admin("TRUNCATE channels.push_host, channels.send_limit, channels.tenant_setting, channels.consent, "
                   "channels.binding, channels.opt_out, channels.opt_in, channels.claim, channels.budget_use, channels.budget_attempt, "
                   "channels.inbox, channels.link")

    def drop(self):
        for db in self._open:
            db.close()
        self.admin(f"DROP DATABASE {self.name} WITH (FORCE)", database="postgres")
        self.admin(f"DROP ROLE {self.user}", database="postgres")
