"""Every read of a pilot run passes this desk (OPR-016; ADR-0130, conditions on the scheduler slice).

Opening a run asks, in this order and before any record is read: is the company made up, is there a grant for this agent
and this person, does `check_run` let it start, and does the usage store give it a share of the day. After that each
read is one call of the Tool API as the person the agent works for, marked as an agent's and tainted, so their rights
are looked up on every call; the desk looks up their role itself before each one. The desk counts the calls and the
rows itself, also those of a run that ends badly, and sets the row limit of a list, so nothing is fetched above the cap.
Answers go through the field filter of that person's role, and only the few fields a reminder needs are handed on. Right before the drafts are kept, one more read with every
tool the run used asks whether the person still has that right; those calls are set aside from the start.
Whatever lies outside (stores, Tool API) is asked in a thread of its own with a time limit, a few at a time for one
company, so one that hangs uses up its own share. A call past its time no longer takes the place of others."""
from __future__ import annotations

import json
import logging
import threading
from datetime import timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from privacy.fields import filter_result
from runtime.kill_switch import Grant
from runtime.model_call_fake import ModelCallRefused
from runtime.schedule import ReadRefused
from toolapi.calls import CallRequest

from .definition import AgentRefused, _need, check_run, grant_expiry
from .reminders import build_drafts
from .usage import SHARES

log = logging.getLogger("pilot")
CALL_TIMEOUT_S, LOOKUP_TIMEOUT_S = 10.0, 2.0    # a Tool API call; a look into a store of the platform
CALLS_PER_COMPANY = 3           # calls of one company that have not come back, in time or late
CALLS_IN_TIME, CALLS_LATE = 60, 300             # of all companies together; late ones are only waiting to end
LIST, INVOICE, CUSTOMER = "sales_invoice.list", "sales_invoice.get", "customer.get"
CHECKS = 3                      # calls and rows kept back for the last look at the rights, one for each tool
_INVOICE = ("id", "customer", "due_date", "outstanding_amount", "state")
HANDED_ON = {LIST: _INVOICE, INVOICE: _INVOICE, CUSTOMER: ("id", "customer_name")}


def grant_agent_id(gateway_id: str) -> str:
    """The id in the grant and on the agent's kill flag, for the id the gateway sees (`agent_<schedule id>`)."""
    return "ag_" + gateway_id.removeprefix("agent_")


class Bounded:
    """Asks something outside and waits for it no longer than `timeout_s`. A thread cannot be ended from here, so a call
    that is late is counted apart: it keeps a place of its company until it ends, and no place of the others."""

    def __init__(self, timeout_s: float = CALL_TIMEOUT_S):
        self._timeout, self._out, self._lock = timeout_s, {}, threading.Lock()
        self._in_time = self._late = 0

    def lookup(self, port):
        """`port(tenant, ...)` with the shorter limit of a store. No answer raises, which its caller takes for a no."""
        return lambda tenant_id, *args: self.call(tenant_id, port, tenant_id, *args,
                                                  timeout_s=min(self._timeout, LOOKUP_TIMEOUT_S))

    def call(self, tenant_id: str, ask, *args, timeout_s: float | None = None):
        with self._lock:
            if self._out.get(tenant_id, 0) >= CALLS_PER_COMPANY:
                raise TimeoutError("earlier calls of this company have not come back")
            if self._in_time >= CALLS_IN_TIME or self._late >= CALLS_LATE:
                log.error("no place for a call: %d in time, %d late, of all companies", self._in_time, self._late)
                raise TimeoutError("too many calls of all companies together")
            self._out[tenant_id] = self._out.get(tenant_id, 0) + 1
            self._in_time += 1
        said, back, late = [], threading.Event(), []

        def work():
            try:
                said.append((True, ask(*args)))
            except BaseException as exc:                          # goes to the thread that waits, never this one
                said.append((False, exc))
            finally:
                self._came_back(tenant_id, back, late)
        try:
            threading.Thread(target=work, name="pilot-call", daemon=True).start()
        except BaseException:                                     # no thread: the call never went out
            self._came_back(tenant_id, back, late)
            raise
        if not back.wait(self._timeout if timeout_s is None else timeout_s):
            with self._lock:
                if not back.is_set():
                    late.append(True)
                    self._in_time, self._late = self._in_time - 1, self._late + 1
            raise TimeoutError("no answer in time")
        good, answer = said[0]
        if good:
            return answer
        if isinstance(answer, Exception):
            raise answer
        raise RuntimeError("the call was cut off") from answer    # a stop signal in there is not one for the program

    def _came_back(self, tenant_id: str, back: threading.Event, late: list) -> None:
        with self._lock:
            back.set()
            self._in_time, self._late = self._in_time - (not late), self._late - bool(late)
            self._out[tenant_id] -= 1
            if not self._out[tenant_id]:
                del self._out[tenant_id]


class NoModel:
    """The scheduler wants a model port for every run. This agent has no model (ADR-0130 item 3)."""
    layers, events = ("tenant", "run"), ()

    def __init__(self, principal: dict, budgets: dict):
        self.principal = principal

    def complete(self, request):
        raise ModelCallRefused(None, "no_model", "the definition allows none")


class PilotKillSource:
    """The scheduler's own look, on every step, at the flags and the grant that `check_run` reads. A store is given up
    after the time that the scheduler allows it, and a company has a share of the places (ADR-0064 item 10)."""

    def __init__(self, defn: dict, flags, grants, ask: Bounded):
        self._defn, self._flags, self._grants, self._ask = defn, flags, grants, ask

    def flag(self, level: str, tenant_id: str, agent_id: str, timeout_s: float):
        keys = {"platform": ("*", self._defn["id"]), "tenant": (tenant_id,), "agent": (grant_agent_id(agent_id),)}
        for key in keys[level]:
            held = self._ask.call(tenant_id, self._flags.get, level, key, timeout_s=timeout_s)
            if held is not False:
                return held
        return False

    def grant(self, tenant_id: str, agent_id: str, timeout_s: float) -> Grant | None:
        g = self._ask.call(tenant_id, self._grants.current, tenant_id, grant_agent_id(agent_id), timeout_s=timeout_s)
        return g and Grant(g["tenant_id"], agent_id, g["version"], g["state"] == "active",
                           int(grant_expiry(self._defn, g).timestamp()))


class Session:
    """The reads and the drafting of one run. It is also the meter `build_drafts` asks."""

    def __init__(self, ports, ask: Bounded, principal: dict, grant: dict, tools: dict, today, last_drafted: dict,
                 before: dict, room: dict):
        self._ports, self._ask, self._grant, self._tools = ports, ask, grant, tools
        self.tenant, self.owner, self.run_id, self.agent = (
            principal[k] for k in ("tenant_id", "on_behalf_of", "run_id", "agent_id"))
        self._roles, self.local_date, self._before = tuple(principal["role_ids"]), today, before
        self.room = room | {k: max(0, room[k] - CHECKS) for k in ("tool_calls", "rows_read")}
        self.used, self._lock = dict.fromkeys(SHARES, 0), threading.Lock()
        self._again: dict = {}                                    # tool -> its last good read, for the look at the end
        self.last_drafted = last_drafted
        self.written, self.skipped, self.more, self.no_room = [], [], False, False

    def left(self, what: str) -> int:
        with self._lock:
            return self.room[what] - self.used[what]

    def read(self, tool: str, args) -> dict:
        if tool not in self._grant["tools"]:
            raise ReadRefused("tool_not_in_grant")
        args, rows = self._take(tool, args)
        answer = self._as_owner(tool, args)
        if answer.get("status") != "ok":
            raise ReadRefused(answer["error"]["code"])
        got = filter_result(self._tools[tool], self._roles, answer["result"], self._tools.values())
        if tool != LIST:
            if not isinstance(got, dict) or got.get("id") != args.get("id"):
                raise ReadRefused("bad_answer")
            self._again[tool] = args
            return self._hand_on(tool, got)
        sent, kept = (r.get("rows") if isinstance(r, dict) else None for r in (answer["result"], got))
        more = got.get("next_cursor") if isinstance(got, dict) else None
        if not isinstance(sent, list) or not isinstance(kept, list) or len(sent) > rows or more == "":
            raise ReadRefused("bad_answer")
        with self._lock:
            self.used["rows_read"] -= rows - len(sent)
        self._again[tool] = {k: v for k, v in args.items() if k != "cursor"} | {"limit": 1}
        return {"rows": [self._hand_on(tool, r) for r in kept], "more": more}

    def still_allowed(self, go_on) -> None:
        """Right before the drafts are kept: one more read with each tool they came from. Its answer is not used.
        `go_on` raises when the agent was stopped, so no read goes out after that. The engine does not say whether a
        record it read a moment ago was deleted or closed to this person, so either way no draft is kept."""
        for tool, args in self._again.items():
            go_on()
            answer = self._as_owner(tool, args)
            if answer.get("status") != "ok":
                code = answer["error"]["code"]
                raise ReadRefused("record_gone" if code == "engine_error" else code)

    def _take(self, tool: str, args) -> tuple:
        """Counts the call and its rows before it goes out. A list may bring as many rows as the run has left."""
        if not isinstance(args, dict):
            raise ReadRefused("invalid_arguments")
        with self._lock:
            left = self.room["rows_read"] - self.used["rows_read"]
            if self.used["tool_calls"] >= self.room["tool_calls"] or left < 1:
                raise ReadRefused("run_cap_reached")
            rows = 1
            if tool == LIST:
                wish = args.get("limit")
                rows = min(wish, left) if type(wish) is int and wish > 0 else left
                args = args | {"limit": rows}
            self.used["tool_calls"] += 1
            self.used["rows_read"] += rows
        return args, rows

    def _as_owner(self, tool: str, args: dict) -> dict:
        """Every call goes out here: first the desk itself looks up that the person still has the role of the schedule.
        The call names that role only, whatever others they have, and the agent. The authorizer looks up both again."""
        try:
            held = self._ports.roles_of(self.tenant, self.owner)  # has its own time limit
        except Exception:
            held = None
        if not isinstance(held, tuple):
            raise ReadRefused("roles_unavailable")
        if not self._roles or not set(self._roles) <= set(held):
            raise ReadRefused("owner_permission_lost")
        return self._ask.call(self.tenant, self._call, tool, args)

    def _call(self, tool: str, args: dict) -> dict:
        return self._ports.service_of(self.tenant).call(CallRequest(
            tool, args, None, self.tenant, self.owner, role_ids=self._roles, session_id=self.run_id, agent_class=True,
            tainted=True, agent_id=self.agent))

    @staticmethod
    def _hand_on(tool: str, record) -> dict:
        return {k: record[k] for k in HANDED_ON[tool] if k in record} if isinstance(record, dict) else {}

    def build(self, rows: list, customers: dict) -> list:
        """The drafts of the fixed code, which runs its whole gate again. What it wrote is kept, to compare with what
        reaches the inbox."""
        run = self._ask.call(self.tenant, self._build, rows, customers)
        if run.stopped is not None:                               # what it had written by then is thrown away
            raise AgentRefused(run.stopped)
        self.skipped += run.skipped
        self.written = json.loads(json.dumps(run.drafts))
        if self.written:
            with self._lock:                                      # the reads of `still_allowed`, after the run is settled
                for k in ("tool_calls", "rows_read"):
                    self.used[k] += len(self._again)
        return self.written

    def _build(self, rows, customers):
        p, g = self._ports, self._grant
        current = p.grants.current(self.tenant, g["agent_id"]) or {}
        return build_drafts(p.defn, g, rows, customers, tool_defs=self._tools, current_version=current.get("version"),
                            now=p.now(), kill=p.flags, meter=self, session_tenant=self.tenant, today=self.local_date,
                            last_reminded=self.last_drafted, tool_calls_used=self.used["tool_calls"])

    def today(self, tenant_id: str, agent_id: str) -> dict:
        return self._before                                       # the day without this run; its own share is held

    def record(self, tenant_id: str, agent_id: str, delta: dict) -> None:
        self.used["drafts"] += delta.get("drafts", 0)             # calls and rows were counted when they went out

    @property
    def grant_version(self) -> int:
        return self._grant["version"]

    def none_kept(self) -> None:
        """No draft of this run is left: the day does not count them. What it read stays counted."""
        self._ask.call(self.tenant, self._ports.usage.no_drafts, self.tenant, self._grant["agent_id"], self.run_id)

    def close(self) -> None:
        """With the limit of a look into a store. Given up, the run keeps the share it had reserved for the day until the
        store has written what it used."""
        self._ask.lookup(self._ports.usage.settle)(self.tenant, self._grant["agent_id"], self.run_id, dict(self.used))


class Desk:
    """`ports`: defn, is_practice, roles_of, tool_defs, service_of, grants, flags, usage, time_zone_of, last_drafted,
    now."""

    def __init__(self, ports: SimpleNamespace, ask: Bounded):
        self._ports, self._ask = ports, ask

    def open(self, principal: dict) -> Session:
        try:
            return self._ask.call(principal["tenant_id"], self._open, principal)
        except AgentRefused as exc:
            raise ReadRefused(exc.code) from None

    def _open(self, who: dict) -> Session:
        p, tenant, agent = self._ports, who["tenant_id"], grant_agent_id(who["agent_id"])
        _need(p.is_practice(tenant) is True, "not_practice_company")
        grant = p.grants.current(tenant, agent)
        _need(isinstance(grant, dict), "grant_not_active")
        now, tools = p.now(), {t["name"]: t for t in p.tool_defs(tenant)}
        day = now.astimezone(timezone.utc).date().isoformat()
        check_run(p.defn, grant, tools, current_version=grant.get("version"), now=now, kill=p.flags,
                  meter=SimpleNamespace(today=lambda t, a: p.usage.today(t, a, day)), session_tenant=tenant)
        _need((grant["agent_id"], grant["owner_id"]) == (agent, who["on_behalf_of"]), "grant_owner")
        try:
            today = now.astimezone(ZoneInfo(p.time_zone_of(tenant))).date()
        except Exception:                                         # no zone, or an unknown one: the date is not known
            raise AgentRefused("time_zone_unknown") from None
        earlier = p.last_drafted(tenant)
        before, room = p.usage.reserve(tenant, agent, day, who["run_id"], grant["caps"])    # last: now it is held
        return Session(p, self._ask, who, grant, tools, today, earlier, before, room)
