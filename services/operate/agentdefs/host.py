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

from runtime.admin_notice import AppNotifier
from runtime.kill_switch import RunGate, SourceKillSwitch
from runtime.schedule import (MAX_SCHEDULES_PER_OWNER, Principal, ReadRefused, Schedule, Scheduler, ScheduleRefused,
                              gateway_agent_id)

from .definition import load_definition
from .desk import CALL_TIMEOUT_S, CUSTOMER, INVOICE, LIST, Bounded, Desk, NoModel, PilotKillSource
from .inbox import DraftInbox
from .messages import explain
from .reminders import clean_name, pick
from .turns import Turns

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
    `time_zone_of(tenant)`, an IANA name; `admins_of(tenant)`, the user ids of its admins. The others are the scheduler's;
    `store` is its `ScheduleStore`, required so that a host cannot forget what was spent without saying so. Drafts are put
    in while that store is held, so no other inbox than the `DraftInbox`, which waits for nothing, is taken (ADR-0167
    item 3). The ports asked about one company get a time limit here: no answer counts as a no, for that company only. The
    owner is told how each run ended, and owner and admins of a pause, in the app (ADR-0169)."""

    def __init__(self, *, enabled=False, is_practice, roles_of, tool_defs, service_of, grants, flags, usage, inbox,
                 time_zone_of, clock, emit, market_for, person_class, admins_of, store, on_alert=None,
                 call_timeout_s=CALL_TIMEOUT_S):
        if not isinstance(inbox, DraftInbox):
            raise TypeError("inbox must be a DraftInbox: one that can wait needs two steps, outside the schedule store")
        self.definition = load_definition()
        self._ask = Bounded(call_timeout_s)
        self._enabled, self._is_practice = enabled, self._ask.lookup(is_practice)
        self._roles_of, self._inbox, self._clock, self._emit = self._ask.lookup(roles_of), inbox, clock, emit
        self._desk = Desk(SimpleNamespace(
            defn=self.definition, is_practice=is_practice, tool_defs=tool_defs, service_of=service_of, grants=grants,
            flags=flags, usage=usage, time_zone_of=time_zone_of, last_drafted=inbox.last_drafted,
            now=lambda: datetime.fromtimestamp(clock(), timezone.utc)), self._ask)
        # places of their own: a system that hangs must not hide the switch, nor a switch that hangs the rest
        self._kill = SourceKillSwitch(PilotKillSource(self.definition, flags, grants, Bounded(call_timeout_s)))
        self._scheduler = Scheduler(
            self._ask.lookup(tool_defs), self._roles_of, NoModel, clock, emit,
            market_for=self._ask.lookup(market_for), person_class=self._ask.lookup(person_class),
            agent_classes=lambda tenant, role: self.definition["data_classes"], kill_switch=self._kill,
            notifier=AppNotifier(self._ask.lookup(admins_of), self._roles_of, emit), tool_port=self._open,
            own_drafts=frozenset({KIND}), store=store, on_alert=on_alert)
        self._sessions: dict = {}             # run id -> its session, until the run is handed over
        self._turns: dict = {}                # agent id -> what it remembers from run to run
        self._runs: dict = {}                 # schedule id -> its last runs
        self._trouble: str | None = None      # why the last tick could not start at all
        self._lock = threading.Lock()

    # -- for the person ---------------------------------------------------------------------------------------------
    def set_up(self, who: Principal, agent_role: str) -> Schedule:
        if self._enabled is not True:
            raise HostRefused("off")
        try:
            made_up = self._is_practice(who.tenant_id)
        except Exception:
            raise HostRefused("platform_unavailable") from None
        if made_up is not True:
            raise HostRefused("not_practice_company")
        return self._scheduler.create(
            who, agent_role=agent_role, tools=tuple(self.definition["tools"]), cadence_s=DAY_S, period_s=DAY_S,
            start_at=int(self._clock()), run_cap=1, period_cap=MAX_SCHEDULES_PER_OWNER)     # no model: nothing is spent

    def stop(self, who: Principal, schedule_id: str) -> Schedule:
        sch = self._scheduler.disable(who, schedule_id)
        self._turns.pop(gateway_agent_id(sch.id), None)           # started again, it reads the list from the top
        return sch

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
        """Their drafts, when they still have the role; each says whether the agent is stopped right now."""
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
        if run["drafts"]:
            parts = ["done", *(["more"] if run["more"] else [])]
        else:
            parts = ["no_room" if run["no_room"] else "done_part" if run["more"] else "done_none"]
        parts += ["left_out"] if run["left_out"] else []
        return " ".join(explain(k, "", locale, **{k: run[k] for k in ("drafts", "left_out")}) for k in parts)

    # -- for the platform's clock -----------------------------------------------------------------------------------
    def tick(self) -> list:
        if self._enabled is not True:
            return []
        runs: list = []

        def hand_over(rec) -> tuple:
            runs.append(self._hand_over(rec))
            return tuple(runs[-1][k] for k in ("drafts", "code", "detail"))
        try:
            self._scheduler.tick(lambda ctx: self._work(ctx), hand_over)
        except ScheduleRefused as exc:
            self._trouble = exc.code
            return []
        except BaseException:                                     # a stop signal: what is not handed over is lost
            self._sessions.clear()
            raise
        self._trouble = None
        return runs

    @property
    def trouble(self) -> str | None:
        """Why the last tick could not start at all, for the process that calls it (`runtime/runner.py`)."""
        return self._trouble

    @property
    def lasting(self) -> bool:
        """Whether its schedules outlive the process: `runtime/runner.py` takes no host without."""
        return self._scheduler.lasting

    def announce_stop(self) -> None:
        self._scheduler.announce_stop()

    def open_runs(self) -> tuple:
        return self._scheduler.open_runs()

    def _open(self, principal: dict):
        session = self._desk.open(principal)
        session.turns = self._turns.setdefault(principal["agent_id"], Turns())
        self._sessions[principal["run_id"]] = session
        return session

    def _work(self, ctx) -> None:
        """The agent: reads on in the list of unpaid invoices, then writes for those whose turn it is, with the fixed
        text. An invoice met in an earlier run is read again first; each new customer is one more read. A record that
        cannot be read is passed over; when that leaves nothing to write, the run is told as a failure."""
        s, rules = self._sessions[ctx.run_id], self.definition["rules"]
        rows, most = s.left("rows_read"), min(s.left("drafts"), s.left("tool_calls") - 1, s.left("rows_read") // 2)
        if most < 1:
            s.no_room = True
            return
        page = ctx.read(LIST, s.turns.query(s.local_date - timedelta(days=rules["min_days_overdue"]))
                        | {"limit": max(rows - 2 * most, rows // 2)})
        due, s.skipped = pick(page["rows"], rules, s.local_date, {})
        s.turns.page(due, page["more"])
        fresh = {r["id"]: r for r in page["rows"] if r.get("id") in [invoice for _, invoice, *_ in due]}
        order, chosen, customers = s.turns.order(s.local_date, s.last_drafted, rules["cooldown_days"]), [], {}
        unread: list = []
        s.more = not s.turns.whole
        for invoice in order:
            row = fresh.get(invoice)
            reads = 2 if row is None else int(row["customer"] not in customers)
            if len(chosen) == s.left("drafts") or min(s.left("tool_calls"), s.left("rows_read")) < reads:
                s.more = True
                break
            row = row or self._read(ctx, INVOICE, invoice, unread)
            if not pick([row], rules, s.local_date, {})[0]:       # paid, changed or gone since it was read
                s.turns.forget(invoice)
                continue
            if row["customer"] not in customers:
                customers[row["customer"]] = self._read(ctx, CUSTOMER, row["customer"], unread)
            if clean_name(customers[row["customer"]].get("customer_name"))[0]:
                chosen.append(row)
            else:                                                 # a customer or a name the person may not see, or none
                s.turns.tried(invoice, s.local_date)
                s.skipped.append((invoice, "customer_unnamed"))
        if unread and not chosen:
            raise unread[-1]
        for draft in s.build(chosen, customers):
            ctx.draft(KIND, draft)

    @staticmethod
    def _read(ctx, tool: str, record_id: str, unread: list) -> dict:
        """One record, or an empty one when the engine does not give it: it is gone, or closed to this person. Any other
        refusal, as of a lost right, ends the run."""
        try:
            return ctx.read(tool, {"id": record_id})
        except ReadRefused as exc:
            if exc.code != "engine_error":
                raise
            unread.append(exc)
            return {}

    def _hand_over(self, rec) -> dict:
        session, sent = self._sessions.pop(rec.run_id, None), 0
        outcome, code, detail = rec.outcome, rec.code, rec.detail
        if rec.outcome == "completed" and (rec.drafts or session.written):
            sent, code, detail = self._put(rec, session)
            outcome = "failed" if code else "completed"
        if code and session and session.written:
            try:
                session.none_kept()
            except Exception as exc:                              # they stay counted: fewer drafts today, never more
                log.error("run %s: the day still counts its drafts: %s", rec.run_id, type(exc).__name__)
        run = {"run_id": rec.run_id, "at": self._clock(), "outcome": outcome, "code": code, "detail": detail,
               "drafts": sent, "more": bool(session and session.more), "no_room": bool(session and session.no_room),
               "left_out": sum(why in ("malformed", "customer_unnamed") for _, why in session.skipped) if session else 0}
        with self._lock:
            self._runs.setdefault(rec.schedule_id, deque(maxlen=RUNS_KEPT)).append(run)
        return run

    def _put(self, rec, session) -> tuple:
        """(how many drafts are new in the inbox, or 0; why none went in; its detail). Runs of other companies may have
        gone in between, so the person's rights are asked once more first. A stop is looked for before each of those
        reads and after the last; the owner's own stop cannot fall between that look and the inbox."""
        detail, gate = "", RunGate(self._kill, session.tenant, gateway_agent_id(rec.schedule_id), session.grant_version,
                                   self._scheduler.silent)

        def go_on(act=lambda: None):
            stop = gate.check(self._clock())                      # with the scheduler's store free: this may take a while
            if stop is not None:
                raise ScheduleRefused(*stop)
            return self._scheduler.unless_changed(rec, act)
        try:
            if [d["args"] for d in rec.drafts] != session.written:
                raise HostRefused("draft_not_from_run")
            session.still_allowed(go_on)
            return go_on(lambda: self._inbox.put(
                session.tenant, session.owner, rec.schedule_id, rec.run_id, session.written, session.local_date,
                self.definition["rules"]["cooldown_days"])), "", ""
        except (HostRefused, ScheduleRefused) as exc:
            code, detail = exc.code, getattr(exc, "detail", "")
        except ReadRefused as exc:
            code, detail = "port_refused", exc.code
        except Exception as exc:
            log.error("run %s: its drafts were not kept: %s", rec.run_id, type(exc).__name__)
            code = "platform_unavailable"
        try:
            self._emit({"type": "agent.run_failed", "tenant_id": session.tenant, "subject": rec.schedule_id,
                        "data": {"run_id": rec.run_id, "slot": rec.slot, "at": self._clock(), "owner_id": session.owner,
                                 "on_behalf_of": session.owner, "code": code, "detail": detail,
                                 "withheld": len(rec.drafts)},    # its cost is in the scheduler's own record
                        "trace": {"model_id": None, "prompt_version": None, "tool": None, "audit_id": None}})
        except Exception:
            log.error("run %s: its drafts were withheld and that was not audited", rec.run_id)
        return 0, code, detail
