"""Runs the reminder agent through the scheduler (OPR-016, ADR-0130 Proposed). Off by default, made-up companies only.

`set_up` makes a schedule for the person who asks, with their own role; it gives no permission. Until somebody with that
right has granted it (OPR-007), every run is refused and says so. `tick` is called by the platform's clock. A finished
run's drafts go to the inbox only when they are, one by one, what the fixed code wrote in that same run. There is no way
from here to send, approve, book or change anything. Every run, refusal and stop is kept for the person who set the
agent up, with a text in their language that says what happened and what they can do."""
from __future__ import annotations

import logging
import threading
from collections import deque
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from runtime.kill_switch import RunGate, SourceKillSwitch
from runtime.schedule import (MAX_SCHEDULES_PER_OWNER, Principal, ReadRefused, Schedule, Scheduler, ScheduleRefused,
                              gateway_agent_id)

from .definition import load_definition
from .desk import CALL_TIMEOUT_S, CUSTOMER, LIST, Bounded, Desk, NoModel, PilotKillSource
from .messages import explain
from .reminders import pick

log = logging.getLogger("pilot")
KIND = "receivables_reminder.draft"     # what it drafts: a text for a person, no call of any tool
DAY_S, RUNS_KEPT = 86400, 30


class HostRefused(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class PilotHost:
    """Ports, each a trusted store or service of the platform: `is_practice(tenant)`, only `True` is a made-up company;
    `roles_of(tenant, user)`; `tool_defs(tenant)`; `service_of(tenant)`, its `ToolCallService`; `grants.current(tenant,
    agent)`, the grant record or None; `flags.get(level, key)`; `usage`, a `UsageStore`; `inbox`, a `DraftInbox`;
    `time_zone_of(tenant)`, an IANA name. The others are the scheduler's."""

    def __init__(self, *, enabled=False, is_practice, roles_of, tool_defs, service_of, grants, flags, usage, inbox,
                 time_zone_of, clock, emit, market_for, person_class, notifier=None, call_timeout_s=CALL_TIMEOUT_S):
        self.definition = load_definition()
        self._enabled, self._is_practice, self._roles_of = enabled, is_practice, roles_of
        self._inbox, self._clock, self._emit = inbox, clock, emit
        self._ask = Bounded(call_timeout_s)
        self._desk = Desk(SimpleNamespace(
            defn=self.definition, is_practice=is_practice, tool_defs=tool_defs, service_of=service_of, grants=grants,
            flags=flags, usage=usage, time_zone_of=time_zone_of, last_drafted=inbox.last_drafted,
            now=lambda: datetime.fromtimestamp(clock(), timezone.utc)), self._ask)
        self._kill = SourceKillSwitch(PilotKillSource(self.definition, flags, grants))
        self._scheduler = Scheduler(
            tool_defs, roles_of, NoModel, clock, emit, market_for=market_for, person_class=person_class,
            agent_classes=lambda tenant, role: self.definition["data_classes"], kill_switch=self._kill,
            notifier=notifier, tool_port=self._open, own_drafts=frozenset({KIND}))
        self._sessions: dict = {}             # run id -> its session, until the run is handed over
        self._runs: dict = {}                 # schedule id -> its last runs
        self._trouble: str | None = None      # why the last tick could not start at all
        self._lock = threading.Lock()

    # -- for the person ---------------------------------------------------------------------------------------------
    def set_up(self, who: Principal, agent_role: str) -> Schedule:
        if self._enabled is not True:
            raise HostRefused("off")
        try:
            made_up = self._ask.call(who.tenant_id, self._is_practice, who.tenant_id)
        except Exception:
            raise HostRefused("platform_unavailable") from None
        if made_up is not True:
            raise HostRefused("not_practice_company")
        return self._scheduler.create(
            who, agent_role=agent_role, tools=tuple(self.definition["tools"]), cadence_s=DAY_S, period_s=DAY_S,
            start_at=int(self._clock()), run_cap=1, period_cap=MAX_SCHEDULES_PER_OWNER)     # no model: nothing is spent

    def stop(self, who: Principal, schedule_id: str) -> Schedule:
        return self._scheduler.disable(who, schedule_id)

    def resume(self, who: Principal, schedule_id: str) -> Schedule:
        return self._scheduler.resume(who, schedule_id)

    def status(self, who: Principal, schedule_id: str, locale: str) -> dict:
        sch = self._scheduler.get(who, schedule_id)
        with self._lock:
            runs = [dict(r) for r in self._runs.get(sch.id, ())]
        for r in runs:
            r["text"] = self._tell(r, locale)
        return {"schedule_id": sch.id, "runs": runs,
                "state": "off" if self._enabled is not True else "on" if sch.active else "paused",
                "trouble": self._trouble and explain(self._trouble, "", locale)}

    def drafts(self, who: Principal, schedule_id: str) -> list:
        """Their drafts, when they still have the role; each says whether the agent has been stopped since."""
        sch = self._scheduler.get(who, schedule_id)
        try:
            roles = tuple(self._roles_of(sch.tenant_id, sch.owner_id))
        except Exception:
            raise ScheduleRefused("roles_unavailable") from None
        if sch.agent_role not in roles:
            raise ScheduleRefused("owner_permission_lost")
        stop = RunGate(self._kill, sch.tenant_id, gateway_agent_id(sch.id)).check(self._clock())
        return [d | {"agent_stopped": stop and stop[0]} for d in self._inbox.items(sch)]

    @staticmethod
    def _tell(run: dict, locale: str) -> str:
        if run["outcome"] != "completed":
            return explain(run["code"], run["detail"], locale)
        parts = ["done" if run["drafts"] else "done_none", *(k for k in ("capped", "left_out") if run[k])]
        return " ".join(explain(k, "", locale, **{k: run[k] for k in ("drafts", "left_out")}) for k in parts)

    # -- for the platform's clock -----------------------------------------------------------------------------------
    def tick(self) -> list:
        if self._enabled is not True:
            return []
        try:
            done = self._scheduler.tick(lambda ctx: self._work(ctx))
        except ScheduleRefused as exc:
            self._trouble = exc.code
            return []
        self._trouble = None
        return [self._hand_over(rec) for rec in done]

    def _open(self, principal: dict):
        session = self._desk.open(principal)
        self._sessions[principal["run_id"]] = session
        return session

    def _work(self, ctx) -> None:
        """The agent: the oldest unpaid invoices, the names of their customers, the fixed text. It reads for as many
        drafts as its share allows: one call for the list, then a call and a row for each customer."""
        s, rules = self._sessions[ctx.run_id], self.definition["rules"]
        most = min(s.room["drafts"], s.room["tool_calls"] - 1, s.room["rows_read"] // 2)
        if most < 1:
            s.capped = True
            return
        until = s.local_date - timedelta(days=rules["min_days_overdue"])
        page = ctx.read(LIST, {"filter": [{"field": "due_date", "op": "lte", "value": until.isoformat()},
                                          {"field": "outstanding_amount", "op": "gt", "value": "0"}],
                               "order_by": {"field": "due_date", "direction": "asc"},
                               "limit": s.room["rows_read"] - most})
        due, s.skipped = pick(page["rows"], rules, s.local_date, s.last_drafted)
        s.capped = page["more"] or len(due) > most
        names, customers = [], {}
        for _, invoice, customer, *_ in due[:most]:
            try:
                if customer not in customers:
                    customers[customer] = ctx.read(CUSTOMER, {"id": customer})
            except ReadRefused as exc:
                if exc.code != "not_found":
                    raise
                customers[customer] = {}
            if customers[customer].get("customer_name"):
                names.append(invoice)
            else:                                                 # the person may not see the customer or the name
                s.skipped.append((invoice, "customer_unseen"))
        for draft in s.build([r for r in page["rows"] if r.get("id") in names], customers):
            ctx.draft(KIND, draft)

    def _hand_over(self, rec) -> dict:
        session, sent = self._sessions.pop(rec.run_id, None), 0
        outcome, code, detail = rec.outcome, rec.code, rec.detail
        if rec.outcome == "completed" and (rec.drafts or session.written):
            code = self._put(rec, session)
            outcome, sent = ("failed", 0) if isinstance(code, str) else ("completed", code)
            code = code if isinstance(code, str) else ""
        run = {"run_id": rec.run_id, "at": self._clock(), "outcome": outcome, "code": code, "detail": detail,
               "drafts": sent, "capped": bool(session and session.capped),
               "left_out": sum(why in ("malformed", "customer_unseen") for _, why in session.skipped) if session else 0}
        with self._lock:
            self._runs.setdefault(rec.schedule_id, deque(maxlen=RUNS_KEPT)).append(run)
        return run

    def _put(self, rec, session):
        """How many drafts are new in the inbox, or the reason why none went in."""
        if [d["args"] for d in rec.drafts] != session.written:
            code = "draft_not_from_run"
        else:
            try:
                return self._inbox.put(session.tenant, session.owner, rec.schedule_id, rec.run_id, session.written,
                                       session.local_date, self.definition["rules"]["cooldown_days"])
            except Exception as exc:
                log.error("run %s: the inbox took no drafts: %s", rec.run_id, type(exc).__name__)
                code = "inbox_unavailable"
        try:
            self._emit({"type": "agent.run_failed", "tenant_id": session.tenant, "subject": rec.schedule_id,
                        "data": {"run_id": rec.run_id, "owner_id": session.owner, "on_behalf_of": session.owner,
                                 "code": code, "withheld": len(rec.drafts)},
                        "trace": {"model_id": None, "prompt_version": None, "tool": None, "audit_id": None}})
        except Exception:
            log.error("run %s: its drafts were withheld and that was not audited", rec.run_id)
        return code
