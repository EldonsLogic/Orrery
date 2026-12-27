"""Where scheduled agents keep their state: schedules, slots, holds, spend, notices, the clock (OPR-013; ADR-0064 items 5
and 7, ADR-0167 Proposed).

One SQLite file for all workers of one machine, like the other stores of Operate. Everything that belongs together is
one transaction of `tx`: only one writer is in it at a time, and it is there completely or not at all when a worker
stops in the middle. Nothing outside the file is asked inside a transaction, so a call that hangs holds up nobody. A
call waits at most `WAIT_S` for another writer; every error is `StoreUnavailable`, and the scheduler then runs nothing.
`create` makes the file, once; a file that is missing or empty is refused, because a new one would forget what was spent.
The format only moves forward, and a program that does not know the file's format, or a file that is not one of ours, does
not touch it.
Every row has its tenant in its key, and every statement names the tenant, except those of the one clock that all
tenants share, marked `ALL_TENANTS`; ids and numbers only, no text of a person, an agent or a model."""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass, fields
from pathlib import Path

from .admin_notice import COST_UNKNOWN, STATES

WAIT_S = 2.0                # how long one call waits for the others; a stop must not wait longer (D-6)
MAX_PERIOD_S = 366 * 86400  # the longest spend window
APPLICATION_ID = 0x53657368 # marks the file as one of ours
KEEP_S = 2 * MAX_PERIOD_S   # spend is forgotten after this; the second year is for a clock that ran ahead


class StoreUnavailable(Exception):
    """The store cannot be read or written. The caller runs nothing."""


class DamagedRow(StoreUnavailable):
    """One row does not hold what a row of its kind holds. ADR-0167 item 4 says who runs nothing until it is repaired."""


@dataclass(frozen=True)
class Schedule:
    id: str
    tenant_id: str
    owner_id: str
    agent_role: str
    tools: tuple
    cadence_s: int
    start_at: int
    run_cap: int          # micro-USD, the PLT-026 `run` layer
    period_s: int
    period_cap: int       # micro-USD per trailing window, held and settled here
    version: int = 1
    active: bool = True


@dataclass(frozen=True)
class Kept:
    """A schedule with what its runs left: the last slot claimed, when that was, and its failed runs in a row."""
    sch: Schedule
    last_slot: int = -1
    claimed_at: float | None = None
    fails: int = 0


@dataclass(frozen=True)
class LostRun:
    sch: Schedule         # as it is now, with the version the run had
    run_id: str
    slot: int
    cost: int             # the whole hold


_COLS = tuple(f.name for f in fields(Schedule))
_INTS = ("cadence_s", "start_at", "run_cap", "period_s", "period_cap", "version", "active")
_ROW = ", ".join(_COLS) + ", last_slot, claimed_at, fails"
MIGRATIONS = (                                                    # forward only: add one, never change one
    ("CREATE TABLE schedule (id TEXT NOT NULL, tenant_id TEXT NOT NULL, owner_id TEXT NOT NULL, agent_role TEXT NOT NULL, "
     "tools TEXT NOT NULL, cadence_s INTEGER NOT NULL, start_at INTEGER NOT NULL, run_cap INTEGER NOT NULL, "
     "period_s INTEGER NOT NULL, period_cap INTEGER NOT NULL, version INTEGER NOT NULL, active INTEGER NOT NULL, "
     "last_slot INTEGER NOT NULL DEFAULT -1, claimed_at REAL, fails INTEGER NOT NULL DEFAULT 0, "
     "PRIMARY KEY (tenant_id, id))",
     "CREATE INDEX schedule_owner ON schedule (tenant_id, owner_id)",
     # the longest window an owner ever set
     "CREATE TABLE owner_window (tenant_id TEXT NOT NULL, owner_id TEXT NOT NULL, window_s INTEGER NOT NULL, "
     "PRIMARY KEY (tenant_id, owner_id))",
     # one open run per schedule; `held` is 0 once a lost run is settled and only its audit is still owed
     "CREATE TABLE open_run (tenant_id TEXT NOT NULL, run_id TEXT NOT NULL, schedule_id TEXT NOT NULL, "
     "owner_id TEXT NOT NULL, version INTEGER NOT NULL, slot INTEGER NOT NULL, held INTEGER NOT NULL CHECK (held >= 0), "
     "until REAL NOT NULL, PRIMARY KEY (tenant_id, run_id), UNIQUE (tenant_id, schedule_id))",
     "CREATE INDEX open_run_owner ON open_run (tenant_id, owner_id)",
     # one row per run, so no run is counted twice
     "CREATE TABLE spend (tenant_id TEXT NOT NULL, run_id TEXT NOT NULL, owner_id TEXT NOT NULL, at REAL NOT NULL, "
     "cost INTEGER NOT NULL CHECK (typeof(cost) = 'integer' AND cost >= 0), PRIMARY KEY (tenant_id, run_id))",
     "CREATE INDEX spend_owner ON spend (tenant_id, owner_id, at)",
     "CREATE TABLE notice (tenant_id TEXT NOT NULL, notice_id TEXT NOT NULL, schedule_id TEXT NOT NULL, "
     "owner_id TEXT NOT NULL, reason TEXT NOT NULL, version INTEGER NOT NULL, at REAL, "
     "attempts INTEGER NOT NULL DEFAULT 0, due REAL NOT NULL DEFAULT 0, PRIMARY KEY (tenant_id, notice_id))",
     "CREATE TABLE clock (one INTEGER PRIMARY KEY CHECK (one = 1), last REAL, backward TEXT NOT NULL)",
     "INSERT INTO clock VALUES (1, NULL, '[]')",
     f"PRAGMA application_id = {APPLICATION_ID}"),
    ("ALTER TABLE notice ADD COLUMN drafts INTEGER NOT NULL DEFAULT 0",
     # 1 once the platform was alerted that it cannot be delivered
     "ALTER TABLE notice ADD COLUMN alerted INTEGER NOT NULL DEFAULT 0",
     # 1 when it is a pause that only the admins are still to be told of
     "ALTER TABLE notice ADD COLUMN owner_told INTEGER NOT NULL DEFAULT 0",
     # when the owner was last told of each way a run can end: {reason: time}
     "ALTER TABLE schedule ADD COLUMN told TEXT NOT NULL DEFAULT '{}'"),
    # its last runs in a row that ended with their process
    ("ALTER TABLE schedule ADD COLUMN interrupted INTEGER NOT NULL DEFAULT 0",
     # its last run with a model call whose cost could not be read, and how many costs that run must have in the feed
     "ALTER TABLE schedule ADD COLUMN owed_run TEXT",
     "ALTER TABLE schedule ADD COLUMN owed_events INTEGER NOT NULL DEFAULT 0"),
)
_NOTICE = ("n.notice_id, n.tenant_id, n.schedule_id, n.owner_id, n.reason, n.version, n.at, s.agent_role, n.drafts, "
           "n.owner_told, n.attempts, n.alerted FROM notice n JOIN schedule s ON s.tenant_id=n.tenant_id AND s.id=n.schedule_id")


class ScheduleStore:
    def __init__(self, path, *, _new=False):
        """Opens the file that `create` made, and brings its format up to date."""
        self._path, self._shared, self._turn = Path(path).resolve(), None, threading.Lock()
        self._migrate(_new)

    @classmethod
    def create(cls, path) -> "ScheduleStore":
        """The set-up step. Refused when there is a file, so it can never hide one that was lost or swapped. The file gets
        its name when it is complete: a set-up that stops in the middle leaves the place free for the next one."""
        made = f"{path}.{secrets.token_hex(4)}.new"
        try:
            os.close(os.open(made, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600))
            try:
                c = sqlite3.connect(made, timeout=WAIT_S, isolation_level=None)
                try:
                    c.execute("PRAGMA journal_mode=WAL")          # kept in the file: readers do not wait for the writer
                finally:
                    c.close()
                cls(made, _new=True)
                os.link(made, path)                               # fails when the name is taken
            finally:
                os.unlink(made)
        except (OSError, sqlite3.Error) as exc:
            raise StoreUnavailable(type(exc).__name__) from None
        return cls(path)

    @classmethod
    def in_memory(cls) -> "ScheduleStore":
        """The same store for one process, gone when it ends. For tests, and for a host that says so."""
        store = cls.__new__(cls)
        store._path, store._turn = None, threading.Lock()
        store._shared = sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)
        store._migrate(True)
        return store

    @property
    def lasting(self) -> bool:
        return self._path is not None

    @contextmanager
    def tx(self, write: bool = True, *, any_format: bool = False):
        """One transaction: kept when the block ends, undone when it raises. Never one inside another."""
        c = self._enter()
        c.text_factory = _text
        try:
            if self._shared is None:
                c.execute("PRAGMA synchronous=FULL")              # what is kept survives a power cut
            c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            if not any_format and (c.execute("PRAGMA user_version").fetchone()[0] != len(MIGRATIONS)
                                   or c.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID):
                raise StoreUnavailable("another format")
            yield Tx(c)
            c.execute("COMMIT")
        except (sqlite3.Error, UnicodeError, OverflowError) as exc:
            raise StoreUnavailable(type(exc).__name__) from exc
        finally:
            if self._shared is None:
                c.close()                                         # undoes what was not kept
            else:
                if c.in_transaction:
                    c.execute("ROLLBACK")
                self._turn.release()

    def whose(self, tenant_id: str, schedule_id: str) -> tuple | None:
        """(owner, agent role) of a schedule as it is now, for whoever has to know who may read about it; None when there is
        none. A store that cannot be read raises: that is not a none."""
        with self.tx(write=False) as db:
            kept = db.get(tenant_id, schedule_id)
        return kept and (kept.sch.owner_id, kept.sch.agent_role)

    def _enter(self):
        if self._shared is not None:
            if not self._turn.acquire(timeout=WAIT_S):
                raise StoreUnavailable("busy")
            return self._shared
        try:                                                      # mode=rw: a missing file is an error, not an empty store
            return sqlite3.connect(self._path.as_uri() + "?mode=rw", uri=True, timeout=WAIT_S, isolation_level=None)
        except sqlite3.Error as exc:
            raise StoreUnavailable(type(exc).__name__) from None

    def _migrate(self, new: bool) -> None:
        with self.tx(any_format=True) as db:                      # one worker at a time; a second one finds it done
            have = db.c.execute("PRAGMA user_version").fetchone()[0]
            if have > len(MIGRATIONS):
                raise StoreUnavailable("made by a later program")
            ours = db.c.execute("PRAGMA application_id").fetchone()[0] == APPLICATION_ID
            if new != (have == 0) or ours == new:
                raise StoreUnavailable("not a store that was set up")
            for steps in MIGRATIONS[have:]:
                for sql in steps:
                    db.c.execute(sql)
            db.c.execute(f"PRAGMA user_version = {len(MIGRATIONS)}")


def _text(raw: bytes):
    """A text that is not UTF-8 stays bytes: it is found out where its row is read, and the other rows are read."""
    try:
        return raw.decode()
    except UnicodeDecodeError:
        return raw


def _json_list(text, kinds: tuple) -> list | None:
    try:
        found = json.loads(text)
    except (ValueError, TypeError):
        return None
    return found if isinstance(found, list) and all(type(v) in kinds for v in found) else None


def _kept(row) -> Kept:
    """Checked by type: SQLite keeps any value in any column, and one that does not fit would end the tick for all."""
    values, (last_slot, claimed_at, fails) = dict(zip(_COLS, row)), row[len(_COLS):]
    tools = _json_list(values["tools"], (str,))
    if not (tools is not None and all(type(values[c]) is str for c in ("id", "tenant_id", "owner_id", "agent_role"))
            and all(type(v) is int for v in (last_slot, fails, *(values[c] for c in _INTS))) and values["cadence_s"] > 0
            and type(claimed_at) in (int, float, type(None))):
        raise DamagedRow("a damaged schedule")
    return Kept(Schedule(**values | {"tools": tuple(tools), "active": bool(values["active"])}), last_slot, claimed_at, fails)


def _whole(total) -> int:
    """SQLite's sum is no whole number as soon as one row is not one."""
    if type(total) is not int:
        raise DamagedRow("a damaged amount")
    return total


class Tx:
    """What can be asked and changed inside one transaction."""

    def __init__(self, c):
        self.c = c

    # -- schedules ----------------------------------------------------------------------------------------------------
    def get(self, tenant_id: str, schedule_id: str) -> Kept | None:
        row = self.c.execute(f"SELECT {_ROW} FROM schedule WHERE tenant_id=? AND id=?", (tenant_id, schedule_id)).fetchone()
        return row and _kept(row)

    def of_owner(self, tenant_id: str, owner_id: str) -> list:
        return [_kept(r) for r in self.c.execute(f"SELECT {_ROW} FROM schedule WHERE tenant_id=? AND owner_id=? "
                                                 "ORDER BY rowid", (tenant_id, owner_id))]

    def put(self, sch: Schedule) -> None:
        """The schedule itself. What its runs left stays."""
        values = [json.dumps(sch.tools) if c == "tools" else int(sch.active) if c == "active" else getattr(sch, c)
                  for c in _COLS]
        new = ", ".join(f"{c}=excluded.{c}" for c in _COLS if c not in ("tenant_id", "id", "owner_id"))
        self.c.execute(f"INSERT INTO schedule ({', '.join(_COLS)}) VALUES ({', '.join('?' * len(_COLS))}) "
                       f"ON CONFLICT (tenant_id, id) DO UPDATE SET {new}", values)

    def mark(self, sch: Schedule, slot: int, at: float | None) -> None:
        self.c.execute("UPDATE schedule SET last_slot=?, claimed_at=? WHERE tenant_id=? AND id=?",
                       (slot, at, sch.tenant_id, sch.id))

    def count_interrupted(self, sch: Schedule, interrupted: bool) -> int:
        """Its runs in a row, this one included, that ended with their process."""
        self.c.execute("UPDATE schedule SET interrupted=CASE WHEN ? THEN interrupted+1 ELSE 0 END WHERE tenant_id=? AND id=?",
                       (interrupted, sch.tenant_id, sch.id))
        return self.c.execute("SELECT interrupted FROM schedule WHERE tenant_id=? AND id=?",
                              (sch.tenant_id, sch.id)).fetchone()[0]

    def owed(self, sch: Schedule) -> tuple | None:
        """(run id, costs it must have in the feed) of the run whose cost could not be read, unchecked."""
        found = self.c.execute("SELECT owed_run, owed_events FROM schedule WHERE tenant_id=? AND id=?",
                               (sch.tenant_id, sch.id)).fetchone()
        return found if found is not None and found[0] is not None else None

    def set_owed(self, sch: Schedule, owed: tuple | None) -> None:
        """None: that pause is over, so the next one is news again."""
        self.c.execute("UPDATE schedule SET owed_run=?, owed_events=? WHERE tenant_id=? AND id=?",
                       (*(owed or (None, 0)), sch.tenant_id, sch.id))
        if owed is None:
            self._set_told(sch, {k: at for k, at in self._told(sch).items() if k != COST_UNKNOWN})

    def _told(self, sch: Schedule) -> dict:
        return json.loads(self.c.execute("SELECT told FROM schedule WHERE tenant_id=? AND id=?",
                                         (sch.tenant_id, sch.id)).fetchone()[0])

    def _set_told(self, sch: Schedule, told: dict) -> None:
        self.c.execute("UPDATE schedule SET told=? WHERE tenant_id=? AND id=?", (json.dumps(told), sch.tenant_id, sch.id))

    def set_fails(self, sch: Schedule, count: int) -> None:
        self.c.execute("UPDATE schedule SET fails=? WHERE tenant_id=? AND id=?", (count, sch.tenant_id, sch.id))

    # -- one owner's budget -------------------------------------------------------------------------------------------
    def window(self, tenant_id: str, owner_id: str) -> int | None:
        row = self.c.execute("SELECT window_s FROM owner_window WHERE tenant_id=? AND owner_id=?",
                             (tenant_id, owner_id)).fetchone()
        return row and _whole(row[0])

    def set_window(self, tenant_id: str, owner_id: str, window_s: int) -> None:
        self.c.execute("INSERT INTO owner_window VALUES (?,?,?) ON CONFLICT (tenant_id, owner_id) "
                       "DO UPDATE SET window_s=excluded.window_s", (tenant_id, owner_id, window_s))

    def spent(self, tenant_id: str, owner_id: str, now: float | None, at_least_s: int = 0) -> int:
        """Over the owner's window, or over `at_least_s` when that is longer."""
        if now is None:
            return 0
        since = now - max(self.window(tenant_id, owner_id) or MAX_PERIOD_S, at_least_s)
        return _whole(self.c.execute("SELECT COALESCE(SUM(cost), 0) FROM spend WHERE tenant_id=? AND owner_id=? AND at>?",
                                     (tenant_id, owner_id, since)).fetchone()[0])

    def held(self, tenant_id: str, owner_id: str) -> int:
        return _whole(self.c.execute("SELECT COALESCE(SUM(held), 0) FROM open_run WHERE tenant_id=? AND owner_id=?",
                                     (tenant_id, owner_id)).fetchone()[0])

    def spend_not_after(self, tenant_id: str, owner_id: str, now: float) -> None:
        """Rows dated ahead of `now` count from now on, for one more window and not for ever."""
        self.c.execute("UPDATE spend SET at=? WHERE tenant_id=? AND owner_id=? AND at>?", (now, tenant_id, owner_id, now))

    # -- runs ---------------------------------------------------------------------------------------------------------
    def open_of(self, sch: Schedule) -> tuple | None:
        """(run id, until) of its open run, unchecked."""
        return self.c.execute("SELECT run_id, until FROM open_run WHERE tenant_id=? AND schedule_id=?",
                              (sch.tenant_id, sch.id)).fetchone()

    def open_run(self, sch: Schedule, run_id: str, slot: int, until: float) -> None:
        """Holds the run's cap. `until`: when a run nobody has settled counts as lost."""
        self.c.execute("INSERT INTO open_run VALUES (?,?,?,?,?,?,?,?)",
                       (sch.tenant_id, run_id, sch.id, sch.owner_id, sch.version, slot, sch.run_cap, until))

    def settle(self, tenant_id: str, owner_id: str, run_id: str, at: float, cost: int) -> bool:
        """The hold becomes the cost, in one step and once per run. False when the run was given up as lost meanwhile:
        its whole hold was booked then, and only a higher cost still changes that."""
        ours = self.c.execute("DELETE FROM open_run WHERE tenant_id=? AND run_id=? AND held>0",
                              (tenant_id, run_id)).rowcount == 1
        self._book(tenant_id, owner_id, run_id, at, cost)
        self.c.execute("DELETE FROM spend WHERE tenant_id=? AND owner_id=? AND at<=?", (tenant_id, owner_id, at - KEEP_S))
        return ours

    def _book(self, tenant_id, owner_id, run_id, at, cost) -> None:
        self.c.execute("INSERT INTO spend (tenant_id, run_id, owner_id, at, cost) VALUES (?,?,?,?,?) "
                       "ON CONFLICT (tenant_id, run_id) DO UPDATE SET cost=MAX(cost, excluded.cost), at=MAX(at, excluded.at)",
                       (tenant_id, run_id, owner_id, at, cost))

    def forget_run(self, tenant_id: str, run_id: str) -> None:
        """The end of a lost run is audited: its schedule is free again."""
        self.c.execute("DELETE FROM open_run WHERE tenant_id=? AND run_id=? AND held=0", (tenant_id, run_id))

    # -- notices ------------------------------------------------------------------------------------------------------
    def add_notice(self, n, due: float = 0, attempts: int = 0, alerted: int = 0) -> None:
        """To be sent from `due` on. The same id again replaces what it says."""
        self.c.execute("INSERT INTO notice (tenant_id, notice_id, schedule_id, owner_id, reason, version, at, drafts, due, "
                       "attempts, alerted) VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT (tenant_id, notice_id) DO UPDATE SET "
                       "reason=excluded.reason, drafts=excluded.drafts, due=excluded.due, attempts=excluded.attempts, "
                       "alerted=excluded.alerted",
                       (n.tenant_id, n.notice_id, n.schedule_id, n.owner_id, n.reason, n.version, n.at, n.drafts, due,
                        attempts, alerted))

    def notices(self, tenant_id: str) -> list:
        return [(*r[:-3], r[-3] == 1) for r in self.c.execute(f"SELECT {_NOTICE} WHERE n.tenant_id=? ORDER BY n.rowid", (tenant_id,))]

    def take_notice(self, tenant_id: str, notice_id: str, now: float, wait) -> tuple | None:
        """Its fields, the attempts before this one and whether the platform was alerted, for the one worker that sends it
        now. The next attempt is due after `wait(attempts)` seconds, also when this worker stops in the middle."""
        row = self.c.execute(f"SELECT {_NOTICE} WHERE n.tenant_id=? AND n.notice_id=? AND n.due<=?",
                             (tenant_id, notice_id, now)).fetchone()
        if row is None:
            return None
        *fields, owner_told, attempts, alerted = row
        self.c.execute("UPDATE notice SET attempts=attempts+1, due=? WHERE tenant_id=? AND notice_id=?",
                       (now + wait(_whole(attempts)), tenant_id, notice_id))
        return (*fields, owner_told == 1), attempts, alerted == 1

    def mark_notice(self, tenant_id: str, notice_id: str, owner_told: bool, alerted: bool) -> None:
        self.c.execute("UPDATE notice SET owner_told=MAX(owner_told, ?), alerted=MAX(alerted, ?) WHERE tenant_id=? "
                       "AND notice_id=?", (owner_told, alerted, tenant_id, notice_id))

    def drop_notice(self, tenant_id: str, notice_id: str, reason: str) -> None:
        """Only while it still says `reason`: another worker may have put the true end of the run there meanwhile."""
        self.c.execute("DELETE FROM notice WHERE tenant_id=? AND notice_id=? AND reason=?", (tenant_id, notice_id, reason))

    def put_off(self, tenant_id: str, notice_id: str, until: float) -> None:
        """The notice that `_settle` left."""
        self.c.execute("UPDATE notice SET due=? WHERE tenant_id=? AND notice_id=?", (until, tenant_id, notice_id))

    def hold_back(self, tenant_id: str, until: float) -> None:
        self.c.execute("UPDATE notice SET due=MAX(due, ?) WHERE tenant_id=?", (until, tenant_id))

    def end_of_run(self, sch: Schedule, notice, again_s: float, started: bool) -> None:
        """Queues how a run ended, in place of the notice `_settle` left for it and of an older one of the same kind that
        still waits. Left out: the same news as in the last `again_s` seconds, and all of it for an owner who stopped the
        agent or is told of its pause. That it may not run (`STATES`) is told once, until a run ends otherwise or the reason
        is another one. Always told: drafts to decide on, and the true end of a run that another worker took for gone and
        told as failed. While that worker may still be sending, the true end waits, so it comes last."""
        own = (sch.tenant_id, notice.notice_id)
        left = self.c.execute("SELECT attempts, due FROM notice WHERE tenant_id=? AND notice_id=?", own).fetchone()
        wrong = started and notice.reason != "run_failed" and (left is None or left[0] != 0)
        self.c.execute("DELETE FROM notice WHERE tenant_id=? AND notice_id=?", own)
        told = self._told(sch)
        over = STATES - {notice.reason} if started or notice.reason in STATES else frozenset()
        again = notice.reason in told and (notice.reason in STATES or 0 <= notice.at - told[notice.reason] < again_s)
        tell = notice.drafts or wrong or sch.active and not again
        told = {k: at for k, at in told.items() if k not in over} | ({notice.reason: notice.at} if tell else {})
        self._set_told(sch, told)
        older = [sch.tenant_id, sch.id, *over, *([notice.reason] if tell else [])]
        kinds = ", ".join("?" * (len(older) - 2))
        tried = self.c.execute("SELECT COALESCE(MAX(attempts), 0), COALESCE(MAX(alerted), 0) FROM notice WHERE tenant_id=? "
                               f"AND schedule_id=? AND reason IN ({kinds}) AND typeof(attempts)='integer'", older).fetchone()
        self.c.execute(f"DELETE FROM notice WHERE tenant_id=? AND schedule_id=? AND reason IN ({kinds})", older)
        if tell:                                                  # the failures go on counting until one is delivered
            self.add_notice(notice, left[1] if wrong and left else 0, *tried)

    # -- the platform's clock: one for all tenants --------------------------------------------------------------------
    def clock(self) -> tuple:
        """(the last accepted reading or None, the readings in a row that were earlier than it)."""
        last, text = self.c.execute("SELECT last, backward FROM clock /* ALL_TENANTS */").fetchone() or (None, "")
        backward = _json_list(text, (int, float))
        if backward is None or type(last) not in (int, float, type(None)):
            raise StoreUnavailable("the clock of all companies is damaged")
        return last, backward

    def set_clock(self, last: float | None, backward: list) -> None:
        self.c.execute("UPDATE clock SET last=?, backward=? /* ALL_TENANTS */", (last, json.dumps(backward)))

    def active(self) -> tuple:
        """(the schedules that are on, {(company, id)} of those that cannot be read)."""
        good, damaged = [], set()
        for row in self.c.execute(f"SELECT {_ROW} FROM schedule WHERE active=1 ORDER BY rowid /* ALL_TENANTS */"):
            try:
                good.append(_kept(row))
            except DamagedRow:
                damaged.add((row[_COLS.index("tenant_id")], row[_COLS.index("id")]))
        return good, damaged

    def due_notices(self, now: float) -> list:
        """One of each tenant first, then their second ones; a notice that failed before comes after a new one."""
        return self.c.execute("SELECT tenant_id, notice_id FROM notice WHERE due<=? ORDER BY ROW_NUMBER() OVER "
                              "(PARTITION BY tenant_id ORDER BY attempts, rowid), attempts, rowid /* ALL_TENANTS */",
                              (now,)).fetchall()

    def a_window_is_shorter_than(self, gap: float) -> bool:
        return self.c.execute("SELECT 1 FROM owner_window WHERE window_s<? /* ALL_TENANTS */", (gap,)).fetchone() is not None

    def shift(self, delta: float) -> None:
        """After a long gap: what was spent and what is held keeps its distance to now."""
        self.c.execute("UPDATE spend SET at=at+? /* ALL_TENANTS */", (delta,))
        self.c.execute("UPDATE open_run SET until=until+? /* ALL_TENANTS */", (delta,))

    def follow_back(self, now: float, until: float) -> None:
        """The clock is consistently earlier: slot marks only ever rise to `now`, and no open run and no notice waits
        longer than `until`. Spend rows stay as they are, so one ahead of now keeps counting."""
        self.c.execute("UPDATE schedule SET last_slot=MAX(last_slot, CAST(? - start_at AS INTEGER) / cadence_s) "
                       "WHERE ? >= start_at AND typeof(cadence_s)='integer' AND cadence_s>0 /* ALL_TENANTS */", (now, now))
        self.c.execute("UPDATE open_run SET until=? WHERE until>? /* ALL_TENANTS */", (until, until))
        self.c.execute("UPDATE notice SET due=? WHERE due>? /* ALL_TENANTS */", (until, until))

    def take_lost(self, now: float, grace: float, mine) -> tuple:
        """Runs whose worker is gone: nobody settled them by `until`. Each costs its whole hold, dated at its deadline,
        and stays open until its end is audited (`forget_run`); a worker that stops before that leaves it to the next
        one, `grace` seconds later. Second: {(company, schedule id)} of runs that cannot be read, their hold apart. Nothing is guessed about
        them, and they stay open."""
        found = self.c.execute("SELECT tenant_id, run_id, schedule_id, owner_id, version, slot, held, until FROM open_run "
                               "WHERE until<? ORDER BY rowid /* ALL_TENANTS */", (now,)).fetchall()
        out, damaged = [], set()
        for tenant_id, run_id, schedule_id, owner_id, version, slot, held, until in found:
            if (tenant_id, run_id) in mine:                       # open in this very process: not lost
                continue
            try:
                kept = self.get(tenant_id, schedule_id)
            except DamagedRow:
                kept = None
            if kept is None or kept.sch.owner_id != owner_id or any(type(v) is not int for v in (version, slot)):
                damaged.add((tenant_id, schedule_id))
                continue
            if type(held) is not int:                             # an amount: it stops its owner only, see `held`
                continue
            if held:
                self._book(tenant_id, owner_id, run_id, until - grace, held)
            self.c.execute("UPDATE open_run SET held=0, until=? WHERE tenant_id=? AND run_id=?",
                           (now + grace, tenant_id, run_id))
            cost = self.c.execute("SELECT cost FROM spend WHERE tenant_id=? AND run_id=?", (tenant_id, run_id)).fetchone()
            sch = Schedule(**vars(kept.sch) | {"version": version})
            out.append(LostRun(sch, run_id, slot, cost[0] if cost else 0))
        return out, damaged
