"""The durable store behind agent run tokens: grants, confirmed schedules and runs (PLT-056; Proposed ADR-0120 item 7).

One SQLite file for the identity processes of one machine, the choice of ADR-0167 for scheduled agents. Grants and runs
share a file because "a grant changes and its open runs end" is one transaction. What a call writes is on the disk before
the call returns. A call waits at most `WAIT_S` for another writer and `WITNESS_WAIT_S` for the witness, then ends in
IDN-078; so does every other failure, and no caller takes that for a yes. The file is made once, by `create`: a missing,
empty, foreign or newer one is refused, because a new one would forget who was stopped.

**An old copy is noticed.** `head` counts the writes, and a witness in a second place (`HeadWitness`) is raised after each
commit and before the write is reported done. A file behind its witness is an older copy: every call is refused until a
person runs `reopen_after_restore`. Claims are not counted, because losing one lets nothing back in.

This module checks no caller: only `agent_runs.AgentRunDesk` writes through it, after it has verified who asks. Every
statement names the company, except those marked `ALL_TENANTS`. Ids, numbers and closed words only."""

import logging
import os
import secrets
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .agent_tokens import AgentGrant
from .errors import IdentityError
from .run_registry import RUN_MAX_AGE, AgentRun, RunStatus

log = logging.getLogger("identity.agent_store")
WAIT_S, WITNESS_WAIT_S = 1.0, 0.4  # together under REGISTRY_MAX_WAIT
APPLICATION_ID, WITNESS_ID = 0x53736801, 0x53736802  # mark the two files as ours
SWEEP_MOST = 200  # runs ended by one sweep; the next one goes on
ACTIVE, REVOKED = "active", "revoked"
STOPPED = frozenset({"paused", "suspended", "killed", REVOKED})  # section 15 of agent-least-privilege
MIGRATIONS = (  # forward only: add one, never change one
    ("CREATE TABLE agent_grant (tenant_id TEXT NOT NULL, grant_id TEXT NOT NULL, agent_id TEXT NOT NULL, "
     "owner_id TEXT NOT NULL, version INTEGER NOT NULL CHECK (version > 0), state TEXT NOT NULL, "
     "max_data_class TEXT NOT NULL, expires_at INTEGER NOT NULL, PRIMARY KEY (tenant_id, grant_id)) STRICT",
     "CREATE UNIQUE INDEX one_grant ON agent_grant (tenant_id, agent_id) WHERE state <> 'revoked'",
     "CREATE TABLE agent_schedule (tenant_id TEXT NOT NULL, schedule_id TEXT NOT NULL, owner_id TEXT NOT NULL, "
     "agent_id TEXT NOT NULL, grant_id TEXT NOT NULL, version INTEGER NOT NULL, start_at INTEGER NOT NULL, "
     "cadence_s INTEGER NOT NULL CHECK (cadence_s > 0), active INTEGER NOT NULL CHECK (active IN (0, 1)), "
     "PRIMARY KEY (tenant_id, schedule_id)) STRICT",
     "CREATE TABLE agent_run (tenant_id TEXT NOT NULL, run_id TEXT NOT NULL, runtime_id TEXT NOT NULL, "
     "agent_id TEXT NOT NULL, grant_id TEXT NOT NULL, grant_version INTEGER NOT NULL, on_behalf_of TEXT NOT NULL, "
     "obo_session_version INTEGER NOT NULL, thread_id TEXT, started_at INTEGER NOT NULL, status TEXT NOT NULL, "
     "version INTEGER NOT NULL, session_id TEXT, schedule_id TEXT, why TEXT, PRIMARY KEY (tenant_id, run_id), "
     "CHECK ((session_id IS NULL) <> (schedule_id IS NULL))) STRICT",
     "CREATE UNIQUE INDEX one_open_run ON agent_run (tenant_id, schedule_id) WHERE status = 'running'",
     "CREATE INDEX open_runs ON agent_run (started_at) WHERE status = 'running'",
     "CREATE TABLE head (one INTEGER PRIMARY KEY CHECK (one = 1), n INTEGER NOT NULL) STRICT",
     "INSERT INTO head VALUES (1, 0)"),
)
WITNESS = (("CREATE TABLE head (one INTEGER PRIMARY KEY CHECK (one = 1), n INTEGER NOT NULL) STRICT",
            "INSERT INTO head VALUES (1, 0)"),)
_GRANT = "tenant_id, agent_id, grant_id, version, state, max_data_class, owner_id, expires_at"
_SCHEDULE = "tenant_id, schedule_id, owner_id, agent_id, grant_id, version, start_at, cadence_s, active"
_RUN = ("tenant_id, run_id, runtime_id, agent_id, grant_id, grant_version, on_behalf_of, obo_session_version, "
        "thread_id, started_at, status, version, session_id, schedule_id")


@dataclass(frozen=True)
class ConfirmedSchedule:
    """What the owner confirmed with their own session: the "stored schedule" of the second check (Q-936)."""
    tenant_id: str
    schedule_id: str
    owner_id: str
    agent_id: str
    grant_id: str
    version: int
    start_at: int
    cadence_s: int
    active: bool = True


def _down(reason: str) -> IdentityError:
    return IdentityError("IDN-078", reason)


class _File:
    """One SQLite file of ours: made once, opened for each transaction, moved forward by format number."""

    def __init__(self, path, mark: int, formats: tuple, wait_s: float, _new: bool = False):
        self.path, self._mark, self._formats, self._wait = Path(path).resolve(), mark, formats, wait_s
        with self.tx(True, any_format=True) as c:
            have = c.execute("PRAGMA user_version").fetchone()[0]
            ours = c.execute("PRAGMA application_id").fetchone()[0] == mark
            if have > len(formats) or _new != (have == 0) or ours == _new:
                raise _down("store_format")
            for steps in formats[have:]:
                for sql in steps:
                    c.execute(sql)
            if have < len(formats):
                c.execute(f"PRAGMA application_id = {mark}")
                c.execute(f"PRAGMA user_version = {len(formats)}")

    @classmethod
    def make(cls, path, *how) -> None:
        """Gets its name when it is complete; refused when the name is taken."""
        made = f"{path}.{secrets.token_hex(4)}.new"
        try:
            os.close(os.open(made, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600))
            try:
                c = sqlite3.connect(made, isolation_level=None)
                try:
                    c.execute("PRAGMA journal_mode=WAL")  # readers do not wait for the writer
                finally:
                    c.close()
                cls(made, *how, _new=True)
                os.link(made, path)
            finally:
                os.unlink(made)
        except (OSError, sqlite3.Error) as exc:
            raise _down("store_set_up") from exc

    @contextmanager
    def tx(self, write: bool, *, any_format: bool = False):
        """One transaction: kept when the block ends, undone when it raises or the process stops."""
        c = None
        try:
            c = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=self._wait, isolation_level=None)
            c.execute("PRAGMA synchronous=FULL")  # what is kept survives a power cut
            c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            if not any_format and (c.execute("PRAGMA user_version").fetchone()[0] != len(self._formats)
                                   or c.execute("PRAGMA application_id").fetchone()[0] != self._mark):
                raise _down("store_format")
            yield c
            c.execute("COMMIT")
        except (sqlite3.Error, ValueError, OverflowError) as exc:  # ValueError: a text or path that is no UTF-8
            log.error("%s cannot be used: %s", self.path.name, type(exc).__name__)
            raise _down("store") from exc
        finally:
            if c is not None:
                c.close()


class HeadWitness:
    """Remembers how far the store had come. Keep it where a restore of the store does not reach: another disk with
    backups of its own. A host may give any object with `read` and `raise_to`; each must end by itself in time."""

    def __init__(self, path):
        self._file = _File(path, WITNESS_ID, WITNESS, WITNESS_WAIT_S)

    @classmethod
    def create(cls, path) -> "HeadWitness":
        _File.make(path, WITNESS_ID, WITNESS, WITNESS_WAIT_S)
        return cls(path)

    def read(self) -> int:
        with self._file.tx(False) as c:
            return c.execute("SELECT n FROM head").fetchone()[0]

    def raise_to(self, n: int) -> None:
        with self._file.tx(True) as c:
            c.execute("UPDATE head SET n=MAX(n, ?)", (n,))


class AgentStore:
    """Implements `AgentGrantPort` and `AgentRunPort`."""

    def __init__(self, path, witness):
        self._file, self._witness = _File(path, APPLICATION_ID, MIGRATIONS, WAIT_S), witness
        with self._tx():  # an old copy, or a new file in place of a lost one, is refused at the start
            pass

    @classmethod
    def create(cls, path, witness) -> "AgentStore":
        """The set-up step, once for each installation."""
        if witness.read() != 0:
            raise _down("store_rolled_back")  # there was a store: this one would forget it
        _File.make(path, APPLICATION_ID, MIGRATIONS, WAIT_S)
        return cls(path, witness)

    @contextmanager
    def _tx(self, write: bool = False, counted: bool = True):
        seen = self._witness.read()  # first: the head only rises, so a snapshot taken later is never behind it
        with self._file.tx(write) as c:
            head = c.execute("SELECT n FROM head").fetchone()[0]
            if head < seen:
                log.error("the agent store is older than its witness (%d, %d): every call is refused", head, seen)
                raise _down("store_rolled_back")
            yield c
            if write and counted:
                head += 1
                c.execute("UPDATE head SET n=?", (head,))
        if write and counted:
            self._witness.raise_to(head)

    @classmethod
    def reopen_after_restore(cls, path, witness) -> "AgentStore":
        """The way back after an old copy was restored, by the person who runs the machine. Nothing in it is trusted to be
        still allowed: every open run ends, every grant that is not revoked is suspended and every schedule is off, so
        their owners decide again. Versions go above any the lost writes can have used, one for each write at most."""
        file, seen = _File(path, APPLICATION_ID, MIGRATIONS, WAIT_S), witness.read()
        with file.tx(True) as c:
            lost = seen - c.execute("SELECT n FROM head").fetchone()[0]
            if lost <= 0:
                raise _down("store_not_restored")
            c.execute("UPDATE agent_grant SET version=version+?, state=CASE state WHEN 'revoked' THEN state ELSE "
                      "'suspended' END /* ALL_TENANTS */", (lost + 1,))
            c.execute("UPDATE agent_schedule SET active=0 /* ALL_TENANTS */")
            c.execute("UPDATE agent_run SET status='cancelled', version=version+1, why='restored' WHERE status='running' "
                      "/* ALL_TENANTS */")
            c.execute("UPDATE head SET n=?", (seen + 1,))
        witness.raise_to(seen + 1)
        return cls(path, witness)

    # -- grants ---------------------------------------------------------------------------------------------------
    def get_grant(self, tenant_id: str, grant_id: str) -> Optional[AgentGrant]:
        return self._grant("grant_id=?", tenant_id, grant_id)

    def grant_of_agent(self, tenant_id: str, agent_id: str) -> Optional[AgentGrant]:
        """The one grant of this agent that is not revoked."""
        return self._grant("agent_id=? AND state<>'revoked'", tenant_id, agent_id)

    def _grant(self, which: str, *ids) -> Optional[AgentGrant]:
        with self._tx() as c:
            row = c.execute(f"SELECT {_GRANT} FROM agent_grant WHERE tenant_id=? AND {which}", ids).fetchone()
        return row and AgentGrant(*row[:4], row[4] == ACTIVE, *row[5:])

    def put_grant(self, g: AgentGrant) -> None:
        """Version 1 is a new grant; any other replaces exactly the version before it, unless that was revoked."""
        with self._tx(True) as c:
            if g.version == 1:
                done = c.execute(f"INSERT INTO agent_grant ({_GRANT}) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                                 (g.tenant_id, g.agent_id, g.grant_id, 1, ACTIVE, g.max_data_class, g.owner_id,
                                  g.expires_at)).rowcount
            else:
                done = c.execute("UPDATE agent_grant SET version=?, state='active', max_data_class=?, expires_at=? WHERE "
                                 "tenant_id=? AND grant_id=? AND version=? AND agent_id=? AND owner_id=? "
                                 "AND state<>'revoked'", (g.version, g.max_data_class, g.expires_at, g.tenant_id,
                                                          g.grant_id, g.version - 1, g.agent_id, g.owner_id)).rowcount
            if done != 1:
                raise IdentityError("IDN-077", "grant_raced")
            self._end_runs(c, "grant_id=?", (g.tenant_id, g.grant_id), "grant_changed")

    def stop_grant(self, tenant_id: str, grant_id: str, state: str) -> None:
        """One write: the grant is off, its version is new and its open runs have ended. A revoked one stays revoked."""
        if state not in STOPPED:
            raise IdentityError("IDN-051")
        with self._tx(True) as c:
            if c.execute("UPDATE agent_grant SET state=?, version=version+1 WHERE tenant_id=? AND grant_id=? "
                         "AND state<>'revoked'", (state, tenant_id, grant_id)).rowcount == 0 and c.execute(
                    "SELECT 1 FROM agent_grant WHERE tenant_id=? AND grant_id=?", (tenant_id, grant_id)).fetchone() is None:
                raise IdentityError("IDN-077", "grant_unknown")
            self._end_runs(c, "grant_id=?", (tenant_id, grant_id), "grant_" + state)

    @staticmethod
    def _end_runs(c, which: str, ids: tuple, why: str) -> None:
        c.execute("UPDATE agent_run SET status='cancelled', version=version+1, why=? WHERE tenant_id=? AND "
                  f"{which} AND status='running'", (why, *ids))

    # -- schedules --------------------------------------------------------------------------------------------------
    def schedule(self, tenant_id: str, schedule_id: str) -> Optional[ConfirmedSchedule]:
        with self._tx() as c:
            return self._schedule(c, tenant_id, schedule_id)

    @staticmethod
    def _schedule(c, *ids) -> Optional[ConfirmedSchedule]:
        row = c.execute(f"SELECT {_SCHEDULE} FROM agent_schedule WHERE tenant_id=? AND schedule_id=?", ids).fetchone()
        return row and ConfirmedSchedule(*row[:-1], row[-1] == 1)

    def put_schedule(self, s: ConfirmedSchedule) -> None:
        """New, or a later version by the same owner."""
        with self._tx(True) as c:
            if c.execute(f"INSERT INTO agent_schedule ({_SCHEDULE}) VALUES (?,?,?,?,?,?,?,?,1) ON CONFLICT "
                         "(tenant_id, schedule_id) DO UPDATE SET agent_id=excluded.agent_id, grant_id=excluded.grant_id, "
                         "version=excluded.version, start_at=excluded.start_at, cadence_s=excluded.cadence_s, active=1 "
                         "WHERE excluded.version>version AND excluded.owner_id=owner_id",
                         (s.tenant_id, s.schedule_id, s.owner_id, s.agent_id, s.grant_id, s.version, s.start_at,
                          s.cadence_s)).rowcount != 1:
                raise IdentityError("IDN-079", "schedule_raced")
            self._end_runs(c, "schedule_id=?", (s.tenant_id, s.schedule_id), "schedule_changed")

    def stop_schedule(self, tenant_id: str, schedule_id: str) -> None:
        with self._tx(True) as c:
            if c.execute("UPDATE agent_schedule SET active=0 WHERE tenant_id=? AND schedule_id=?",
                         (tenant_id, schedule_id)).rowcount != 1:
                raise IdentityError("IDN-079", "schedule_unknown")
            self._end_runs(c, "schedule_id=?", (tenant_id, schedule_id), "schedule_off")

    # -- runs --------------------------------------------------------------------------------------------------------
    def start_run(self, run: AgentRun, now: int, schedule: Optional[ConfirmedSchedule] = None) -> None:
        """Written only while the grant, and the schedule it was checked against, are still what they were."""
        with self._tx(True) as c:
            if c.execute("SELECT 1 FROM agent_grant WHERE tenant_id=? AND grant_id=? AND agent_id=? AND version=? "
                         "AND state='active' AND expires_at>?",
                         (run.tenant_id, run.grant_id, run.agent_id, run.grant_version, now)).fetchone() is None:
                raise IdentityError("IDN-077")
            if run.schedule_id is not None and (schedule is None or not schedule.active or schedule != self._schedule(
                    c, run.tenant_id, run.schedule_id)):
                raise IdentityError("IDN-079", "schedule_raced")
            if c.execute(f"INSERT INTO agent_run ({_RUN}) VALUES (?,?,?,?,?,?,?,?,?,?,'running',1,?,?) "
                         "ON CONFLICT DO NOTHING",
                         (run.tenant_id, run.run_id, run.runtime_id, run.agent_id, run.grant_id, run.grant_version,
                          run.on_behalf_of, run.obo_session_version, run.thread_id, run.started_at, run.session_id,
                          run.schedule_id)).rowcount != 1:
                raise IdentityError("IDN-079", "run_id_used")

    def get_run(self, tenant_id: str, run_id: str) -> Optional[AgentRun]:
        with self._tx() as c:
            row = c.execute(f"SELECT {_RUN} FROM agent_run WHERE tenant_id=? AND run_id=?", (tenant_id, run_id)).fetchone()
        return row and _run(row)

    def claim_mint(self, tenant_id: str, run_id: str, version: int) -> bool:
        with self._tx(True, counted=False) as c:
            return c.execute("UPDATE agent_run SET version=version+1 WHERE tenant_id=? AND run_id=? AND version=? "
                             "AND status='running'", (tenant_id, run_id, version)).rowcount == 1

    def end_run(self, tenant_id: str, run_id: str, status: RunStatus, why: str, runtime_id: Optional[str] = None) -> bool:
        """False when it had ended before: the first end stands. `runtime_id`: only a run this account started."""
        if status not in (RunStatus.FINISHED, RunStatus.CANCELLED):
            raise IdentityError("IDN-051")
        with self._tx(True) as c:
            row = c.execute("SELECT runtime_id FROM agent_run WHERE tenant_id=? AND run_id=?", (tenant_id, run_id)).fetchone()
            if row is None or runtime_id not in (None, row[0]):
                raise IdentityError("IDN-079", "run_unknown")
            return c.execute("UPDATE agent_run SET status=?, version=version+1, why=? WHERE tenant_id=? AND run_id=? AND "
                             "status='running'", (status.value, why, tenant_id, run_id)).rowcount == 1

    def sweep(self, now: int) -> tuple:
        """Ends the runs whose process is gone: too old for a token (`RUN_MAX_AGE`), or dated ahead by as much."""
        with self._tx(True) as c:
            rows = c.execute(f"SELECT {_RUN} FROM agent_run WHERE status='running' AND (started_at<? OR started_at>?) "
                             "ORDER BY started_at LIMIT ? /* ALL_TENANTS */",
                             (now - RUN_MAX_AGE, now + RUN_MAX_AGE, SWEEP_MOST)).fetchall()
            for row in rows:
                c.execute("UPDATE agent_run SET status='finished', version=version+1, why='swept' WHERE tenant_id=? AND "
                          "run_id=?", row[:2])
        return tuple(_run(row) for row in rows)


def _run(row: tuple) -> AgentRun:
    try:
        return AgentRun(*row[:10], RunStatus(row[10]), *row[11:])
    except ValueError as exc:
        raise _down("run_row") from exc
