"""What each agent has used today, and what a run may still use (OPR-016; ADR-0130, conditions on the scheduler slice).

`reserve` checks the caps of the day and takes the run's share in one database transaction, so runs that start at the
same moment, in one process or in several, never get more than the cap together. A run holds its whole share until
`settle` gives back what it did not use; one that crashes, or whose use is not known, keeps it. A run id is claimed
once.
One file, counters only; the day is the UTC date, which no setting of a company can move."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager

from .definition import AgentRefused, _int, _need

SHARES = ("tool_calls", "rows_read", "drafts")
_SUM = ("SELECT COUNT(*), COALESCE(SUM(tool_calls), 0), COALESCE(SUM(rows_read), 0), COALESCE(SUM(drafts), 0) "
        "FROM usage WHERE tenant=? AND agent=? AND day=?")


class UsageStore:
    def __init__(self, path: str):
        self._path = path
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        with self._open() as c:
            c.execute("CREATE TABLE IF NOT EXISTS usage (tenant TEXT NOT NULL, agent TEXT NOT NULL, day TEXT NOT NULL, "
                      "run TEXT NOT NULL, tool_calls INTEGER NOT NULL, rows_read INTEGER NOT NULL, drafts INTEGER "
                      "NOT NULL, settled INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (tenant, agent, run))")

    @contextmanager
    def _open(self):
        """One transaction that no other writer can get into; rolled back when anything goes wrong in it."""
        c = sqlite3.connect(self._path, timeout=5, isolation_level=None)
        try:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=FULL")                  # a reservation survives a power cut
            c.execute("BEGIN IMMEDIATE")
            yield c
            c.execute("COMMIT")
        finally:
            c.close()

    @staticmethod
    def _sum(c, *key) -> dict:
        return dict(zip(("runs", *SHARES), c.execute(_SUM, key).fetchone()), model_cost_micro_usd=0)

    def today(self, tenant_id: str, agent_id: str, day: str) -> dict:
        """The five counters `check_run` reads, runs under way counted with all they hold."""
        try:
            with self._open() as c:
                return self._sum(c, tenant_id, agent_id, day)
        except sqlite3.Error:
            raise AgentRefused("usage_unreadable") from None

    def reserve(self, tenant_id: str, agent_id: str, day: str, run_id: str, caps: dict) -> tuple:
        """(the day's counters without this run, what this run may use), or a refusal that changes nothing."""
        cap = caps["per_day"]
        try:
            with self._open() as c:
                claimed = c.execute("SELECT 1 FROM usage WHERE tenant=? AND agent=? AND run=?",
                                    (tenant_id, agent_id, run_id)).fetchone()
                _need(claimed is None, "run_claimed")
                used = self._sum(c, tenant_id, agent_id, day)
                _need(all(used[k] < cap[k] for k in ("runs", *SHARES)), "daily_cap_reached")
                room = {k: min(caps["per_run"][k], cap[k] - used[k]) for k in SHARES}
                c.execute("INSERT INTO usage (tenant, agent, day, run, tool_calls, rows_read, drafts) "
                          "VALUES (?,?,?,?,?,?,?)", (tenant_id, agent_id, day, run_id, *(room[k] for k in SHARES)))
        except sqlite3.Error:
            raise AgentRefused("usage_unreadable") from None
        return used, room

    def no_drafts(self, tenant_id: str, agent_id: str, run_id: str) -> None:
        """None of a settled run's drafts was kept. One that still holds its share keeps it."""
        try:
            with self._open() as c:
                c.execute("UPDATE usage SET drafts=0 WHERE tenant=? AND agent=? AND run=? AND settled=1",
                          (tenant_id, agent_id, run_id))
        except sqlite3.Error:
            raise AgentRefused("usage_unrecordable") from None

    def settle(self, tenant_id: str, agent_id: str, run_id: str, used: dict) -> None:
        """Once per run, and never for more than it holds."""
        _need(isinstance(used, dict) and set(used) == set(SHARES) and all(_int(v) for v in used.values()),
              "usage_unrecordable")
        v = [used[k] for k in SHARES]
        try:
            with self._open() as c:
                done = c.execute("UPDATE usage SET tool_calls=?, rows_read=?, drafts=?, settled=1 WHERE tenant=? AND "
                                 "agent=? AND run=? AND settled=0 AND tool_calls>=? AND rows_read>=? AND drafts>=?",
                                 (*v, tenant_id, agent_id, run_id, *v)).rowcount
        except sqlite3.Error:
            raise AgentRefused("usage_unrecordable") from None
        _need(done == 1, "usage_unrecordable")
