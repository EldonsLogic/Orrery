"""Scheduled agents with budgets (OPR-013, first slice; ADR-0064 Proposed). Deterministic, port-based, no host.

A schedule belongs to one tenant and one owner, both from the verified principal; its agent role must be one of the
owner's own roles, and its tools must be on that role's agent menu (`allowlist.resolve_allowlist`) and pass the
draft-only rule. At run time the owner's roles and the tools are re-checked: losing the role suspends (ALP-026), and
every suspension queues a notice for the tenant's admins (`admin_notice`), sent outside the lock, retried with back-off.
A run only sees a `RunContext` (caller, complete, draft, read): the model-call port sits behind a private wrapper that forces
taint (ALP-019), masks identifiers in every inline text block (OPR-026), meters the run from the port's own events and
enforces the wall-clock limit. Before any model port is made, the tenant's market is checked (OPR-026, ADR-0076
item 11): unknown, or Egypt with no recorded approval, refuses the run (`market_unknown`, `market_not_approved`).
The run's principal names a data-class ceiling: the highest class of the agent's own definition, refused when it is
missing or above what the owner may read (ALP-010, ALP-016).
The kill switch and the agent's grant are looked up again before a slot is claimed, before the model port is made,
before the run starts, before and after every model call, before every draft, at the end and once more before `tick`
returns the drafts (`kill_switch.RunGate`); a stop is final for its run.
Records are read through `read` only, from the injected `tool_port` (OPR-016): one session per run, opened for the run's
principal and closed after it, tools of the schedule only, the switch and the time looked at before and after.
Drafts are re-checked and marked tainted, their arguments kept as plain JSON values; the owner's role and data class are
looked up once more before they are handed over; nothing executes; no ledger, stock,
tax, e-invoice or payroll write is a schedulable tool.
Budget: the run cap is held against the schedule's trailing window before the run and is the `run` layer of the PLT-026
port, which must also carry a `tenant` layer; after the run the hold settles to the metered cost, never below zero and
at the full hold when the cost cannot be attributed. Any error fails closed. Every change, refusal and run is audited.
This is defence in depth inside one process, not a sandbox: agent code is platform code, never model output."""
from __future__ import annotations

import copy
import json
import logging
import math
import re
import secrets
import signal
import threading
import time
import weakref
from datetime import datetime, timezone
from dataclasses import dataclass, replace

from . import authority as A
from .admin_notice import notice_for
from .allowlist import resolve_allowlist
from .kill_switch import RunGate
from .model_call_fake import DATA_CLASSES, REF_TRUST, ModelCallRefused, content_hash
from .redact import verify_redacted

from privacy.market import MarketRefused, check_market
from privacy.mask import mask

log = logging.getLogger("schedule")
CODES = frozenset({"invalid_schedule", "not_found", "tenant_mismatch", "owner_mismatch", "role_escalation",
                   "tool_not_allowed", "draft_only", "owner_permission_lost", "budget_exhausted", "overlap",
                   "clock_fault", "port_refused", "run_failed", "run_timeout", "audit_unavailable",
                   "tenant_budget_missing", "schedule_limit", "roles_unavailable", "platform_unavailable",
                   "already_active", "schedule_changed", "market_unknown", "market_not_approved",
                   "kill_switch_engaged", "grant_not_active", "data_class_missing", "data_class_above_owner"})
FIELDS = ("agent_role", "tools", "cadence_s", "start_at", "run_cap", "period_s", "period_cap")
# Platform defaults (ADR-0064 item 6; placeholders per Q-156, UNVERIFIED against real pricing).
MIN_CADENCE_S, MIN_PERIOD_S, MAX_PERIOD_S = 300, 86400, 366 * 86400
MAX_CAP = 50_000_000                    # micro-USD (USD 50): per run, and per owner over the window (>= a day)
MAX_SCHEDULES_PER_OWNER = 10            # active schedules
MAX_RUN_S = 600                         # wall clock per run
MAX_STEP_S = 31 * 86400                 # a larger forward gap is a fresh start (ledger shifted, nothing caught up)
REBASE_AFTER = 3                        # consecutive, mutually consistent backward readings before a rebase
MAX_EPOCH_S = 4_102_444_800             # 2100-01-01: a larger reading is a clock fault
MAX_DRAFTS = 50                         # proposals per run (keeps the review queue reviewable)
NOTICE_BASE_S, NOTICE_MAX_BACKOFF_S = 300, 86400  # admin notice retry: doubling from 5 minutes, at most a day apart
NOTICE_PASS_S = 2.0                     # wall-clock budget for sending notices in one tick (slow channels wait)
MAX_FAILURES = 3                        # consecutive self-caused failed runs before the schedule is suspended
SELF_CAUSED = frozenset({"run_failed", "tool_not_allowed", "draft_only"})  # platform outages never count
TRACED = frozenset({"agent.run_started", "agent.run_completed", "agent.run_failed", "agent.tool_proposed",
                    "agent.budget_exceeded"})   # registry: requires_trace
READ_VERBS = frozenset({"get", "list"})  # `export` is egress (Tool API section 11), not a read
# Rigid-zone words, matched as substrings of the lowercased name with separators removed (GLPosting, salesinvoice).
RIGID_SUBSTRINGS = ("invoice", "zatca", "fatoora", "wps", "posting", "tax", "payroll", "salary", "payslip", "ledger",
                    "journal", "zakat", "gosi", "withholding", "bank", "iban")
RIGID_TOKENS = frozenset({"gl", "vat"})  # too short for substring matching (global, private): whole tokens only
HARD_STOP = (KeyboardInterrupt, SystemExit, GeneratorExit)
AGENT_CLASSES = DATA_CLASSES[:3]        # C3 for an agent is an open founder question (agent-least-privilege OQ-5)
_SPLIT = re.compile(r"[^a-z0-9]+")
_CAMEL = re.compile(r"([a-z0-9])([A-Z])")
_WORD = re.compile(r"[a-z][a-z0-9_]{0,63}")
_RUNS: dict = {}                        # opaque run token -> run state; the agent's functions hold only the token


def _tokens(name: str) -> set:
    return {t for t in _SPLIT.split(_CAMEL.sub(r"\1_\2", name).lower()) if t}


def _rigid(name: str) -> bool:
    flat = _SPLIT.sub("", name.lower())
    return any(w in flat for w in RIGID_SUBSTRINGS) or bool(_tokens(name) & RIGID_TOKENS)


def _plain(value):
    """The value rebuilt from JSON's own types, so that no object of the agent outlives its run. What strict JSON in
    UTF-8 cannot hold (also NaN, Infinity and half a surrogate pair, which Python lets through) raises here, inside the
    agent's run, and is the agent's failure. So does a name that is no text: JSON would write 1 as "1", and of two names
    that become one the other value would be lost without a word."""
    def rebuilt(v):
        if isinstance(v, dict):
            rows = list(v.items())
            if any(type(name) is not str for name, _ in rows):
                raise TypeError("a name that is no text")
            return {name: rebuilt(x) for name, x in rows}
        return [rebuilt(x) for x in v] if isinstance(v, (list, tuple)) else v
    return json.loads(json.dumps(rebuilt(value), allow_nan=False, ensure_ascii=False).encode("utf-8"))


def _ctx_functions(token: str):
    """Plain functions whose only captured value is the token string (no bound method, meter or drafts list)."""
    def caller():
        return copy.deepcopy(_RUNS[token]["caller"])

    def complete(request):
        return _RUNS[token]["complete"](request)

    def draft(tool, args):
        return _RUNS[token]["draft"](tool, args)

    def read(tool, args):
        return _RUNS[token]["read"](tool, args)
    return caller, complete, draft, read


def gateway_agent_id(sid: str) -> str:
    """The agent id the gateway sees for a schedule (its principal's `agent_id`); the kill-switch flag is keyed by it."""
    return f"agent_{sid}"


class ScheduleRefused(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = (code if code in CODES else "run_failed"), detail


class ReadRefused(Exception):
    """A record port refuses to open a run or to answer a read. `code` is one closed word; free text is dropped."""

    def __init__(self, code: str):
        self.code = code if isinstance(code, str) and _WORD.fullmatch(code) else ""
        super().__init__(self.code)


@dataclass(frozen=True)
class Principal:
    """The verified session (never a request body): tenant, user and that user's current role ids."""
    tenant_id: str
    user_id: str
    role_ids: tuple

    def __post_init__(self):
        if not (isinstance(self.tenant_id, str) and self.tenant_id and isinstance(self.user_id, str) and self.user_id
                and isinstance(self.role_ids, tuple) and all(isinstance(r, str) and r for r in self.role_ids)):
            raise ScheduleRefused("role_escalation", "malformed principal")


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
class RunRecord:
    run_id: str
    schedule_id: str
    slot: int
    outcome: str          # completed | refused | failed
    code: str = ""
    detail: str = ""
    cost: int = 0
    drafts: tuple = ()    # ({tool, args, tainted}) proposals for the human review queue; empty unless completed
    tainted: bool = True  # every scheduled run is tainted (ALP-019)


def _run_id(sch, slot: int) -> str:
    return f"srun_{sch.id}_v{sch.version}_{slot}"


def _owner(sch) -> tuple:
    return (sch.tenant_id, sch.owner_id)


def _int(v, lo, hi) -> bool:
    return type(v) is int and lo <= v <= hi


class _TickTime:
    """The clock as one tick reads it, for all of its runs. Every usable reading counts, whoever took it. One that is
    earlier than another means the clock was set back, nobody knows by how much: from then on this tick has no time."""

    def __init__(self, clock, start):
        self._clock, self.start, self._latest, self.went_back = clock, start, start, False
        # An agent may take steps from several threads. The lock lets its own thread in again: while the host's clock runs,
        # Python may drop an object of the agent, and the `__del__` of that object may take a step.
        self._turn = threading.RLock()

    def read(self):
        """The time now, or None when it is unknown."""
        with self._turn:
            before = self._latest                                 # a reading from inside this one is later than it
            try:
                t = self._clock()
                if not (isinstance(t, (int, float)) and not isinstance(t, bool) and 0 <= t <= MAX_EPOCH_S):
                    return None                                   # nan compares False
            except Exception:
                return None
            self.went_back = self.went_back or t < before
            self._latest = max(self._latest, t)
            return None if self.went_back else t


class _Meter:
    """Private wrapper around the port: forces taint, attributes committed cost to this run, enforces the deadline and
    the kill switch. A run is open until its agent has returned: work the agent left running gets no draft and no model
    call through after that. `_door` guards this and is held for these few lines only, never while something that may
    hang is asked (the port, the audit, the switch, the clock, what the agent hands over). It lets its own thread in
    again: Python may drop an object of the agent there, and the `__del__` of that object may take a step."""

    def __init__(self, port, sch: Schedule, run_id: str, times: _TickTime, began, gate: RunGate):
        self._port, self._sch, self._run_id, self._times = port, sch, run_id, times
        self.deadline, self._gate = began + MAX_RUN_S, gate
        self.cost, self.unattributed, self.calls, self.last_trace = 0, False, 0, None
        self.over: str | None = None                              # the code of the first wrong time
        self._told: dict = {}                                     # id of a step's refusal -> (weak ref, code, detail)
        self._door, self._closed, self._out = threading.RLock(), False, 0    # `_out`: model calls that have not ended
        self.interrupted = False                                  # set by the Ctrl-C handler, which may take no lock

    def _tell(self, exc, code: str, detail: str = ""):
        self._told[id(exc)] = weakref.ref(exc), code, detail
        return exc

    def refuse(self, code: str) -> "ScheduleRefused":
        return self._tell(ScheduleRefused(code), code)

    def told(self, exc) -> tuple:
        """What a refusal that leaves the agent says: the code its step gave it, whatever the agent wrote on it since.
        One no step of this run raised is the agent's own failure. (`over` and the gate keep a wrong time and a stop.)"""
        ref, *said = self._told.get(id(exc), (None, "", ""))      # by identity: a hash would run the agent's code
        return tuple(said) if ref is not None and ref() is exc else ("run_failed", "")

    def check_deadline(self):
        if self.over is None:
            now = self._times.read()
            if now is not None and now <= self.deadline:
                return now
            self.over = "clock_fault" if now is None else "run_timeout"
        raise ScheduleRefused(self.over)                          # final for its run, also when the clock recovers

    def check_step(self):
        """Around every step of the run: in time, and neither switched off nor without a good grant right now."""
        _refuse_if_stopped(self._gate, self.check_deadline())

    def _refuse_if_over(self) -> None:
        """Under the door, the last thing before a step takes effect."""
        if self._closed or self.interrupted:
            raise self.refuse("run_failed")

    def close(self) -> None:
        """The agent has returned. A call still out may hang, so nobody waits for it: what it costs is not known, and
        the run settles at the full hold."""
        with self._door:
            self._closed = True
            self.unattributed = self.unattributed or self._out > 0

    def keep(self, drafts: list, draft: dict) -> None:
        with self._door:
            self._refuse_if_over()
            if len(drafts) >= MAX_DRAFTS:
                raise ScheduleRefused("run_failed", "too many drafts")
            drafts.append(draft)

    def complete(self, request: dict) -> dict:
        request = _mask_blocks(_plain(dict(request, thread_tainted=True)))   # unreadable: the agent's own failure
        self.check_step()                                         # after it: reading the request may take long (D-6)
        before, charged = self._seen(), True
        with self._door:
            self._refuse_if_over()
            self.calls += 1
            self._out += 1
        try:
            reply = copy.deepcopy(self._port.complete(request))
        except ModelCallRefused as exc:
            charged = not exc.reservation_released
            raise self._tell(exc, "port_refused", exc.code)
        except Exception as exc:                                  # the port failed, not the schedule
            raise self.refuse("platform_unavailable") from exc
        finally:
            self._attribute(before, charged)
            with self._door:
                self._out -= 1                                    # only now: its cost is booked
        self.check_step()                                         # stopped during the call: the reply is not handed over
        return reply

    def read(self, desk, tools: tuple, tool, args):
        """One read of the run's own session at the record port. Its answer reaches the agent as plain JSON values, and
        only while the run is open and not stopped. A refusal keeps the port's word; the agent may go on without it."""
        tool, args = _plain([tool, args])
        self.check_step()
        if not isinstance(tool, str) or tool not in tools:
            raise self.refuse("tool_not_allowed")
        with self._door:
            self._refuse_if_over()
        try:
            answer = _plain(desk.read(tool, args))
        except ReadRefused as exc:
            raise self._tell(exc, "port_refused", exc.code)
        except Exception as exc:                                  # no port, or it failed: not the schedule
            raise self.refuse("platform_unavailable") from exc
        self.check_step()
        with self._door:
            self._refuse_if_over()
        return answer

    def _seen(self):
        try:
            return len(self._port.events)
        except Exception:
            return None

    def _attribute(self, before, charged: bool) -> None:
        """Only meter.ai_usage events of this tenant and run, new since the call began, with an int cost >= 0."""
        if before is None:
            self.unattributed = True
            return
        try:
            new = [e for e in self._port.events[before:] if isinstance(e, dict) and e.get("type") == "meter.ai_usage"
                   and e.get("tenant_id") == self._sch.tenant_id and e.get("correlation_id") == self._run_id]
            costs = [e["data"]["cost_micro_usd"] for e in new]
        except Exception:
            self.unattributed = True
            return
        if any(not _int(c, 0, MAX_CAP) for c in costs) or (charged and not costs):
            self.unattributed = True      # settle at the full hold (F1, F6)
        cost = sum(c for c in costs if _int(c, 0, MAX_CAP))
        with self._door:                                          # calls of several threads may end at once
            self.cost += cost
        if new and isinstance(new[-1].get("trace"), dict):
            self.last_trace = {k: v for k, v in new[-1]["trace"].items() if k in ("model_id", "prompt_version")}

    def settled(self) -> int:
        return max(self.cost, self._sch.run_cap) if self.unattributed else self.cost


def _refuse_if_stopped(gate: RunGate, now) -> None:
    stop = gate.check(now)
    if stop is not None:
        raise ScheduleRefused(*stop)


def _mask_blocks(request: dict) -> dict:
    """OPR-026: identifiers masked in the text of every inline block (reference blocks carry no text). A block whose
    text changed is marked `pd` (masking never clears personal data) and its content hash, if any, recomputed. A
    `pd_none` becomes `pd` unless the block passes `redact.verify_redacted` (a regex finds no name, so masking cannot
    confirm it; model-call contract section 3)."""
    blocks = request.get("blocks")
    if not isinstance(blocks, list):
        return request
    out = []
    for b in blocks:
        if isinstance(b, dict) and b.get("trust") not in REF_TRUST and isinstance(b.get("text"), str):
            text = mask(b["text"])
            if text != b["text"] or ("pd_none" in (b.get("flags") or []) and not verify_redacted(b)):
                flags = [f for f in (b.get("flags") or []) if f != "pd_none"]
                b = dict(b, text=text, flags=flags + ([] if "pd" in flags else ["pd"]))
                if "content_hash" in b:
                    b["content_hash"] = content_hash(text)
        out.append(b)
    return dict(request, blocks=out)


class RunContext:
    """What an agent gets. No port, drafts list or schedule is reachable as an attribute."""
    __slots__ = ("run_id", "caller", "complete", "draft", "read")

    def __init__(self, run_id, caller, complete, draft, read):
        self.run_id, self.caller, self.complete, self.draft, self.read = run_id, caller, complete, draft, read


class Scheduler:
    """`tool_defs(tenant)` and `roles_of(tenant, user)` read trusted stores; `port_factory(principal, budgets)` returns
    a model-call port bound to that principal with at least a `tenant` and a `run` layer; `clock()` gives epoch
    seconds; `emit(record)` is the audit sink; `market_for(tenant)` gives the tenant's market from a trusted store
    (required: there is no default, so a host cannot forget the OPR-026 market check); `agent_classes(tenant, role)`
    gives the `data_classes` of the definition of the agent with that role and `person_class(tenant, user)` the highest
    class that person may read now, both from trusted stores and required too; `notifier.notify(notice)` tells
    the tenant's admins that a schedule was suspended (ALP-026). With no notifier, notices stay pending (logged once).
    `kill_switch` (`engaged` and `grant`, by tenant and agent) is required: a due slot of an agent that is killed or has
    no good grant is dropped, never deferred (ALP-025), and a stop seen during a run, or before `tick` returns,
    discards its drafts; anything but `False` counts as engaged. It is never called while the scheduler lock is held.
    `tool_port(principal)` opens the run's reads and gives a session with `read(tool, args)` and `close()`; without one
    nothing can be read. `own_drafts` names draft kinds that are no tool call: an agent with such kinds drafts them only.
    A host with a signal handler of its own calls `announce_stop` in it before it raises; Python's own Ctrl-C is
    announced here. Any other stop signal (`HARD_STOP`) that leaves an agent is that agent's failure."""

    def __init__(self, tool_defs, roles_of, port_factory, clock, emit, *, market_for, agent_classes, person_class,
                 kill_switch, notifier=None, tool_port=None, own_drafts=frozenset()):
        if not (tool_port is None or callable(tool_port)):
            raise TypeError("tool_port must be callable")
        if not (isinstance(own_drafts, frozenset) and all(isinstance(k, str) for k in own_drafts)):
            raise TypeError("own_drafts must be a frozenset of names")
        self._tool_port, self._own_drafts = tool_port, own_drafts
        if not (callable(market_for) and callable(agent_classes) and callable(person_class)):
            raise TypeError("market_for, agent_classes and person_class are required")
        if not (callable(getattr(kill_switch, "engaged", None)) and callable(getattr(kill_switch, "grant", None))):
            raise TypeError("kill_switch needs an engaged and a grant method")
        self._kill = kill_switch
        if notifier is not None and not callable(getattr(notifier, "notify", None)):
            raise TypeError("notifier needs a notify method")
        self._notifier, self._notices = notifier, []   # [notice, attempts, next attempt time], undelivered (ALP-026)
        self._defs, self._roles_of, self._factory = tool_defs, roles_of, port_factory
        self._market_for, self._agent_classes, self._person_class = market_for, agent_classes, person_class
        self._clock, self._emit = clock, emit
        self._s: dict = {}
        self._last_slot: dict = {}
        self._claimed_at: dict = {}   # sid -> the tick time of the latest claimed slot (re-keys the mark on an edit)
        self._ledger: dict = {}       # (tenant, owner) -> [(time, settled micro-USD)], kept across schedules
        self._window: dict = {}       # (tenant, owner) -> longest period_s ever set (never shortened)
        self._backward: list = []     # consecutive backward clock readings (rebase after REBASE_AFTER)
        self._held: dict = {}
        self._fails: dict = {}
        self._inflight: set = set()
        self._last_now = None
        self._stopping = False
        self._lock = threading.RLock()

    def announce_stop(self) -> None:
        """For the host's signal handler, before it raises (it takes no lock): the program is stopping. No further run
        starts here, and a stop signal that ends the open run does not count against its schedule."""
        self._stopping = True

    # -- schedule changes -------------------------------------------------------------------------------------------
    def create(self, who: Principal, *, tenant_id=None, owner_id=None, **spec) -> Schedule:
        try:
            if tenant_id is not None and tenant_id != who.tenant_id:
                raise ScheduleRefused("tenant_mismatch")
            if owner_id is not None and owner_id != who.user_id:
                raise ScheduleRefused("owner_mismatch")
            if set(spec) != set(FIELDS):
                raise ScheduleRefused("invalid_schedule")
            sch = Schedule(f"sch_{secrets.token_hex(8)}", who.tenant_id, who.user_id, **spec)
            self._check(who, sch)
            with self._lock:
                self._one_more(sch)
                self._audit("agent.schedule_created", sch, who)
                self._s[sch.id] = sch
                self._widen(sch)
                return sch
        except ScheduleRefused as exc:
            self._refused_change(who, None, exc)
            raise

    def update(self, who: Principal, schedule_id: str, **changes) -> Schedule:
        try:
            if not changes or not set(changes) <= set(FIELDS):
                raise ScheduleRefused("invalid_schedule")
            old = self.get(who, schedule_id)
            sch = replace(old, version=old.version + 1, **changes)
            self._check(who, sch)
            with self._lock:
                self._unchanged(old)
                changed = sorted(k for k in changes if changes[k] != getattr(old, k))
                self._audit("agent.schedule_updated", sch, who, changed_fields=changed)
                self._s[sch.id] = sch
                if {"cadence_s", "start_at"} & set(changed):
                    self._rekey(sch)
                self._widen(sch)
                return sch
        except ScheduleRefused as exc:
            self._refused_change(who, schedule_id, exc)
            raise

    def disable(self, who: Principal, schedule_id: str) -> Schedule:
        with self._lock:
            try:
                sch = replace(self.get(who, schedule_id), active=False)
            except ScheduleRefused as exc:
                self._refused_change(who, schedule_id, exc)       # ADR-0064 item 8: a refused change is audited
                raise
            self._audit("agent.schedule_disabled", sch, who)
            self._s[sch.id] = sch
            return sch

    def get(self, who: Principal, schedule_id: str) -> Schedule:
        if not isinstance(who, Principal):
            raise ScheduleRefused("role_escalation", "malformed principal")
        sch = self._s.get(schedule_id)
        if sch is None or sch.tenant_id != who.tenant_id:
            raise ScheduleRefused("not_found")                    # no cross-tenant existence oracle
        if sch.owner_id != who.user_id:
            raise ScheduleRefused("owner_mismatch")
        return sch

    def get_for_reading(self, who: Principal, schedule_id: str) -> Schedule:
        """Their schedule, when they may now read what its runs left: both the role and the data class are looked up."""
        sch = self.get(who, schedule_id)
        refusal, _ = self._owner_now(sch)
        if refusal is not None:
            raise ScheduleRefused(*(refusal if isinstance(refusal, tuple) else (refusal,)))
        return sch

    def resume(self, who: Principal, schedule_id: str) -> Schedule:
        """The owner re-activates a suspended or disabled schedule; the owner's spend ledger is kept."""
        try:
            old = self.get(who, schedule_id)
            if old.active:
                raise ScheduleRefused("already_active")           # resume never resets a running schedule's count
            sch = replace(old, active=True, version=old.version + 1)
            self._check(who, sch)
            with self._lock:
                self._unchanged(old)
                self._one_more(sch)
                key = _owner(sch)
                if self._spent(key, self._last_now) + self._owner_held(key) + sch.run_cap > sch.period_cap:
                    raise ScheduleRefused("budget_exhausted")     # still exhausted: stays paused (Q-598)
                self._audit("agent.schedule_resumed", sch, who, spent=self._spent(key, self._last_now))
                self._s[sch.id] = sch
                self._fails.pop(sch.id, None)
                return sch
        except ScheduleRefused as exc:
            self._refused_change(who, schedule_id, exc)
            raise

    def _one_more(self, sch: Schedule) -> None:
        """Under the lock: room for one more active schedule of this owner."""
        if sum(1 for s in self._s.values() if s.active and _owner(s) == _owner(sch)) >= MAX_SCHEDULES_PER_OWNER:
            raise ScheduleRefused("schedule_limit")

    def _unchanged(self, old: Schedule) -> None:
        """Under the lock: nobody changed, stopped or suspended it while the stores were asked."""
        if self._s[old.id] is not old:
            raise ScheduleRefused("schedule_changed")

    def period_spent(self, who: Principal, schedule_id: str) -> int:
        """The owner's spend over the window: one ledger for all of that owner's schedules."""
        with self._lock:
            return self._spent(_owner(self.get(who, schedule_id)), self._last_now)

    def period_held(self, who: Principal, schedule_id: str) -> int:
        with self._lock:
            return self._owner_held(_owner(self.get(who, schedule_id)))

    def _rekey(self, sch: Schedule) -> None:
        """A new cadence or start changes what a slot number means: the old mark would hide runs for months. Re-key
        it to the slot, under the new timing, of the moment the last slot was claimed (no repeat, no gap)."""
        at = self._claimed_at.get(sch.id)
        if at is None:
            self._last_slot.pop(sch.id, None)
        else:
            self._last_slot[sch.id] = int((at - sch.start_at) // sch.cadence_s) if at >= sch.start_at else -1

    def _widen(self, sch: Schedule) -> None:
        self._window[_owner(sch)] = max(self._window.get(_owner(sch), 0), sch.period_s)

    def _owner_held(self, key) -> int:
        return sum(v for sid, v in self._held.items() if _owner(self._s[sid]) == key)

    def _spent(self, key, now) -> int:
        if now is None:
            return 0
        w = self._window.get(key, MAX_PERIOD_S)
        return sum(c for t, c in self._ledger.get(key, ()) if t > now - w)

    def _check(self, who: Principal, s: Schedule) -> None:
        """Never under the lock: it asks the stores for tool definitions and data classes, and one that is slow or hangs
        would hold up every other change, also the one that switches an agent off."""
        if not isinstance(who, Principal):
            raise ScheduleRefused("role_escalation", "malformed principal")
        if not (isinstance(s.agent_role, str) and _int(s.cadence_s, MIN_CADENCE_S, MAX_PERIOD_S)
                and _int(s.period_s, max(s.cadence_s, MIN_PERIOD_S), MAX_PERIOD_S) and _int(s.start_at, 0, MAX_EPOCH_S)
                and _int(s.period_cap, 1, MAX_CAP) and _int(s.run_cap, 1, s.period_cap)
                and isinstance(s.tools, tuple) and s.tools and len(set(s.tools)) == len(s.tools)
                and all(isinstance(t, str) for t in s.tools)):
            raise ScheduleRefused("invalid_schedule")
        if s.agent_role not in who.role_ids:                     # roles only from the verified principal (a tuple)
            raise ScheduleRefused("role_escalation")
        self._check_tools(s)
        self._ceiling(s)

    def _ceiling(self, s: Schedule) -> str:
        """The highest data class this agent may send to a model: that of its own definition. One above the owner's is
        refused, not lowered (ALP-010), and so is a missing or unreadable one: it is never "no limit" (ALP-016)."""
        try:
            own, person = self._agent_classes(s.tenant_id, s.agent_role), self._person_class(s.tenant_id, s.owner_id)
        except Exception as exc:                                  # the store failed, not the schedule
            raise ScheduleRefused("platform_unavailable") from exc
        if not (isinstance(own, (list, tuple)) and own and all(c in AGENT_CLASSES for c in own)):
            raise ScheduleRefused("data_class_missing", "agent")
        if person not in DATA_CLASSES:
            raise ScheduleRefused("data_class_missing", "owner")
        top = max(own, key=DATA_CLASSES.index)
        if DATA_CLASSES.index(top) > DATA_CLASSES.index(person):
            raise ScheduleRefused("data_class_above_owner")
        return top

    def _check_tools(self, s: Schedule) -> None:
        try:
            defs = self._defs(s.tenant_id)
        except Exception as exc:                                  # the store failed, not the schedule
            raise ScheduleRefused("platform_unavailable") from exc
        allow = resolve_allowlist(defs, (s.agent_role,))
        for name in s.tools:
            if name not in allow.menu:
                raise ScheduleRefused("tool_not_allowed")
            if self._draft_only_refusal(name, allow.defs[name], allow.menu[name].risk_class):
                raise ScheduleRefused("draft_only")

    @staticmethod
    def _draft_only_refusal(name: str, d: dict, risk: str) -> bool:
        domain, _, verb = name.partition(".")
        last = name.rpartition(".")[2]                            # the verb of a multi-dot name (crm.note.delete)
        if A.tool_refusal(name, d) or risk == "R2" or last in A.NEVER_VERBS:
            return True
        if verb == "export" or last == "export":
            return True                                           # egress always needs a human (Tool API section 11)
        if name.endswith(".transition") or verb == "transition" or "transitions" in d:
            return True                                           # a move is chosen per call; never scheduled
        if verb in READ_VERBS and d.get("kind") == "read":
            return False
        if d.get("kind") != "write" or d.get("entity_class") != "plain":
            return True                                           # missing kind or class is never plain
        return any(_rigid(seg) for seg in name.split(".")) or A.posting_entity(d, domain)

    def _record(self, type_: str, tenant_id, subject, data: dict, trace=None) -> None:
        rec = {"type": type_, "tenant_id": tenant_id, "subject": subject, "data": data}
        if trace is not None:
            rec["trace"] = trace
        try:
            self._emit(rec)
        except Exception as exc:                                  # no audit, no change and no run
            raise ScheduleRefused("audit_unavailable") from exc

    def _audit(self, type_: str, sch: Schedule, who: Principal | None, _meter=None, **data) -> None:
        # Contract 4 requires a trace on agent run records (an AI model took part): model and prompt version come
        # from the port's own metering of this run, or are null before any call; never content.
        trace = None
        if type_ in TRACED:
            seen = (_meter.last_trace if _meter is not None else None) or {}
            trace = {"model_id": seen.get("model_id"), "prompt_version": seen.get("prompt_version"),
                     "tool": data.get("tool"), "audit_id": None}
        self._record(type_, sch.tenant_id, sch.id, {
            "actor_id": who.user_id if who else "scheduler", "owner_id": sch.owner_id, "on_behalf_of": sch.owner_id,
            "at": self._last_now, "version": sch.version, "agent_role": sch.agent_role, "tools": list(sch.tools),
            "run_cap": sch.run_cap, "period_cap": sch.period_cap, "cadence_s": sch.cadence_s, **data}, trace)

    def _refused_change(self, who, schedule_id, exc: ScheduleRefused) -> None:
        if exc.code == "audit_unavailable" or not isinstance(who, Principal):
            return
        try:
            self._record("agent.schedule_change_refused", who.tenant_id, schedule_id,
                         {"actor_id": who.user_id, "code": exc.code, "at": self._last_now})
        except ScheduleRefused:
            log.error("schedule change refusal not audited: %s", exc.code)

    # -- runs -------------------------------------------------------------------------------------------------------
    def tick(self, agent) -> list:
        if self._stopping:                                        # an empty list would read as "nothing was due"
            raise ScheduleRefused("platform_unavailable", "stopping")
        with self._lock:
            now = self._clock()
            last = self._last_now
            if not (isinstance(now, (int, float)) and not isinstance(now, bool) and math.isfinite(now)
                    and 0 <= now <= MAX_EPOCH_S):
                self._clock_event("agent.scheduler_clock_fault", last)
                raise ScheduleRefused("clock_fault")              # the rejected reading is not stored
            if last is not None and now < last:
                self._backward = (self._backward if self._backward and now >= self._backward[-1] else []) + [now]
                if len(self._backward) < REBASE_AFTER:
                    self._clock_event("agent.scheduler_clock_fault", last)
                    raise ScheduleRefused("clock_fault")
                self._rebase(now, last)                           # the clock is consistently earlier: follow it
                return []
            self._backward = []
            if last is not None and now - last > MAX_STEP_S:      # a long gap: fresh start, spend still counts
                self._clock_event("agent.scheduler_clock_gap", last)
                self._shift_ledger(now - last)
            elif last is not None and any(now - last > w for w in self._window.values()):
                self._clock_event("agent.scheduler_clock_gap", last)   # spend ages out of an owner's window
            self._last_now = now
            ids = list(self._s)
        out, begun, times = [], {}, _TickTime(self._clock, now)   # begun: run id -> (schedule, meter, gate)
        try:
            for sid in ids:
                if self._stopping or times.went_back:             # no time: the slots stay due for the next tick
                    break
                try:
                    rec = self._run(sid, times, agent, begun)
                except Exception as exc:                           # one schedule never ends the tick for others
                    log.error("schedule %s failed: %s", sid, type(exc).__name__)
                    rec = RunRecord(f"srun_{sid}_x", sid, -1, "failed",
                                    exc.code if isinstance(exc, ScheduleRefused) else "run_failed")
                if rec is not None:
                    out.append(rec)
            self._send_notices(now)
            for i, rec in enumerate(out):
                if rec.drafts:
                    out[i] = self._last_look(rec, times, *begun[rec.run_id])
            with self._lock:                                      # one look for all: a change came before it or waits
                for i, rec in enumerate(out):
                    if rec.drafts and self._changed(begun[rec.run_id][0]):
                        out[i] = self._withhold(rec, *begun[rec.run_id][:2], "schedule_changed")
                return out
        except HARD_STOP:                                         # nobody gets `out`: the drafts of the runs that had
            for rec in out:                                       # finished are lost, and the audit says so
                if rec.drafts:
                    self._withhold(rec, *begun[rec.run_id][:2], "run_failed", "interrupted")
            raise

    def _changed(self, sch: Schedule) -> bool:
        """Under the lock: disabled, suspended or edited since its run was claimed."""
        cur = self._s[sch.id]
        return not cur.active or cur.version != sch.version

    def unless_changed(self, rec: RunRecord, act):
        """`act()` in one step with every stop, pause and edit of the run's schedule: one that came first refuses it, one
        that comes now waits. For a host that keeps the drafts of a finished run; `act` must not wait for anything."""
        with self._lock:
            cur = self._s[rec.schedule_id]
            if not cur.active or rec.run_id != _run_id(cur, rec.slot):
                raise ScheduleRefused("schedule_changed")
            return act()

    def _last_look(self, rec: RunRecord, times: _TickTime, sch: Schedule, meter: _Meter, gate: RunGate) -> RunRecord:
        """A finished run's drafts waited while other schedules ran and notices went out: they are withheld when the
        agent was stopped or lost its grant meanwhile, when the time is unknown, or when the owner no longer has the
        role or the data class the agent works with (their next slot suspends the schedule). The spend stays settled."""
        refusal, _ = self._owner_now(sch)
        at = times.read()
        stop = gate.check(times.start if at is None else at)      # no time: a grant is not called expired for it
        if stop is None and at is None:
            stop = ("clock_fault",)
        if stop is None and refusal is not None:
            stop = refusal if isinstance(refusal, tuple) else (refusal,)
        return rec if stop is None else self._withhold(rec, sch, meter, *stop)

    def _withhold(self, rec: RunRecord, sch: Schedule, meter: _Meter, code: str, detail: str = "") -> RunRecord:
        try:                                                      # no cost here: `agent.run_completed` told it
            self._audit("agent.run_failed", sch, None, meter, run_id=rec.run_id, slot=rec.slot, code=code,
                        detail=detail, withheld=len(rec.drafts))
        except ScheduleRefused:
            log.error("run %s: its drafts were withheld and that was not audited", rec.run_id)
            code, detail = "audit_unavailable", code
        return replace(rec, outcome="failed", code=code, detail=detail, drafts=())

    def pending_notices(self, tenant_id: str) -> tuple:
        """Undelivered notices of one tenant. For the host and tests only: never behind a tenant-facing route."""
        if not (isinstance(tenant_id, str) and tenant_id):
            raise ValueError("tenant_id is required")
        with self._lock:
            return tuple(p[0] for p in self._notices if p[0].tenant_id == tenant_id)

    def _send_notices(self, now) -> None:
        """Outside the lock, on a tick that runs. Never dropped: a failed notice is retried after a doubling interval
        (at most NOTICE_MAX_BACKOFF_S), logged at its first failure and when the interval grows. After one failure a
        tenant's other notices wait for the next tick, and the pass stops at NOTICE_PASS_S, so one tenant's slow or
        broken channel cannot hold back the tick. The schedule stays suspended whatever happens here."""
        if self._notifier is None:
            return                                                # logged once, when the notice was queued
        with self._lock:
            todo, self._notices = self._notices, []
        done, keep, failed_tenants, stop_at = 0, [], set(), time.monotonic() + NOTICE_PASS_S
        try:
            for p in todo:
                n, attempts, due = p
                if due > now or n.tenant_id in failed_tenants or time.monotonic() >= stop_at:
                    keep.append(p)
                    done += 1
                    continue
                try:
                    self._notifier.notify(n)
                except Exception as exc:
                    failed_tenants.add(n.tenant_id)
                    wait = min(NOTICE_BASE_S * 2 ** min(attempts, 20), NOTICE_MAX_BACKOFF_S)
                    if attempts == 0 or wait > NOTICE_BASE_S * 2 ** min(attempts - 1, 20):
                        log.error("suspension notice %s not delivered (attempt %d, next in %d s): %s", n.notice_id,
                                  attempts + 1, wait, type(exc).__name__)
                    keep.append([n, attempts + 1, now + wait])
                else:
                    if attempts:
                        log.info("suspension notice %s delivered after %d failed attempts", n.notice_id, attempts)
                done += 1
        finally:
            with self._lock:
                self._notices = keep + todo[done:] + self._notices

    def _clock_event(self, type_: str, last) -> None:
        try:
            data = {} if last is None else {"last_accepted": datetime.fromtimestamp(last, timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")}                            # registry: last_accepted is a timestamp string
            self._record(type_, "platform", None, data)   # platform events (contract 4 section 3)
        except ScheduleRefused:
            log.error("%s not audited", type_)

    def _shift_ledger(self, delta) -> None:
        for key, rows in self._ledger.items():
            self._ledger[key] = [(t + delta, c) for t, c in rows]

    def _rebase(self, now, last) -> None:
        """Follow a clock that is consistently earlier. Spend rows are kept as they are (a row ahead of now keeps
        counting) and slot marks only ever rise, so no slot runs twice and the cap still binds."""
        self._clock_event("agent.scheduler_clock_rebase", last)
        self._backward, self._last_now = [], now
        for sid, sch in self._s.items():
            cur = int((now - sch.start_at) // sch.cadence_s) if now >= sch.start_at else -1
            self._last_slot[sid] = max(self._last_slot.get(sid, -1), cur)

    def _due(self, sid: str, now):
        """Under the lock: (schedule, slot) when a slot is due, else (None, -1). Changes nothing."""
        sch = self._s.get(sid)
        if sch is None or not sch.active or now < sch.start_at:
            return None, -1
        slot = int((now - sch.start_at) // sch.cadence_s)
        if slot <= self._last_slot.get(sid, -1) or now - self._claimed_at.get(sid, -math.inf) < MIN_CADENCE_S:
            return None, -1                                       # real-time floor: start_at edits cannot speed it up
        return sch, slot

    def _owner_now(self, sch: Schedule) -> tuple:
        """Never under the lock, like `_check`: (why the owner's agent may not run now or None, its data-class ceiling)."""
        try:
            roles = self._roles_of(sch.tenant_id, sch.owner_id)
        except Exception:
            roles = None
        if not isinstance(roles, tuple):
            return "roles_unavailable", None
        if sch.agent_role not in roles:
            return "owner_permission_lost", None
        try:
            return None, self._ceiling(sch)
        except ScheduleRefused as exc:                            # a class the owner lost is a permission lost (ALP-026)
            lost = exc.code == "data_class_above_owner"
            return "owner_permission_lost" if lost else (exc.code, exc.detail), None

    def _check_owner(self, sch: Schedule, ceiling: str) -> None:
        """At the end of a run: its drafts rest on what the owner and the agent might read when it was claimed."""
        refusal, now = self._owner_now(sch)
        if refusal is not None:
            raise ScheduleRefused(*(refusal if isinstance(refusal, tuple) else (refusal,)))
        if now != ceiling:                                        # the agent's own definition was changed
            raise ScheduleRefused("schedule_changed")

    def _claim(self, seen: Schedule, now, stop, refusal):
        """Under the lock: re-read the schedule and claim its slot, or say why not. Returns (sch, slot, refusal). `stop`
        (the gate's answer) and `refusal` (`_owner_now`) were looked up for `seen` before the lock was taken: when the
        schedule was edited meanwhile, its slot stays due for the next tick."""
        sch, slot = self._due(seen.id, now)
        if sch is None or stop is None and sch is not seen:
            return None, -1, None
        if stop is None and sch.id in self._inflight:
            return sch, slot, "overlap"
        self._last_slot[sch.id] = slot
        self._claimed_at[sch.id] = now
        if stop is not None:
            return sch, slot, stop                                # the slot is claimed, so it is dropped (ALP-025)
        if refusal is not None:
            return sch, slot, refusal
        if self._spent(_owner(sch), now) + self._owner_held(_owner(sch)) + sch.run_cap > sch.period_cap:
            return sch, slot, "budget_exhausted"
        self._inflight.add(sch.id)
        self._held[sch.id] = sch.run_cap
        return sch, slot, None

    def _open_reads(self, principal: dict):
        if self._tool_port is None:
            return None
        try:
            return self._tool_port(copy.deepcopy(principal))
        except ReadRefused as exc:
            raise ScheduleRefused("port_refused", exc.code) from None
        except Exception as exc:
            raise ScheduleRefused("platform_unavailable") from exc

    def _settled_at(self, times, meter):
        """Spend is dated when it settles, after the run's last charge, never before the tick (the owner window is real
        time) and never after the run's deadline. An unknown time (`_TickTime`) or a too-late reading dates it at the
        deadline (fail closed, bounded) and is audited as a clock fault. Returns (time, hard stop to re-raise or None)."""
        if meter is None:
            return times.start, None                              # nothing was charged
        hi, t, stop = meter.deadline, None, None
        try:
            t = times.read()
        except BaseException as exc:                              # a hard stop: settle first, re-raise after
            stop = exc
        if t is not None and t <= hi:
            return t, stop
        try:
            with self._lock:                                      # last_accepted is read under the lock
                last = self._last_now
            self._clock_event("agent.scheduler_clock_fault", last)
        except BaseException as exc:                              # the audit never blocks settlement
            log.error("settlement clock fault not audited")
            if stop is None and not isinstance(exc, Exception):
                stop = exc                                        # a hard stop is re-raised after settling
        return hi, stop

    def _suspend(self, sid: str, reason: str) -> None:
        cur = self._s[sid]
        try:
            self._audit("agent.schedule_suspended", cur, None, reason=reason)
        finally:                                                  # suspend even if the audit fails
            self._s[sid] = replace(self._s[sid], active=False)
            try:
                self._notices.append([notice_for(cur.tenant_id, cur.id, cur.owner_id, reason, cur.version,
                                                 self._last_now), 0, -math.inf])
                if self._notifier is None:
                    log.error("schedule %s suspended; no notifier, so its admin notice stays pending", sid)
            except ValueError:
                log.error("schedule %s suspended without an admin notice", sid)

    def _run_agent(self, agent, ctx: RunContext, meter: _Meter, sid: str) -> None:
        """The only place where the agent's code runs. Whatever leaves it is judged here, by its real type and identity,
        and goes on as a refusal made here: outside, nothing asks an object of the agent anything (an attribute, a hash
        or a copy could raise a stop signal). A Ctrl-C under Python's own handler is told from a KeyboardInterrupt that
        the agent raises by the call of that handler: it announces the stop, this run gets no further step, and the program
        stops whatever the agent does with it."""
        ended = None

        def ctrl_c(signum, frame):
            meter.interrupted = True
            self.announce_stop()
            signal.default_int_handler(signum, frame)
        listen = signal.getsignal(signal.SIGINT) is signal.default_int_handler
        try:
            if listen:
                try:
                    signal.signal(signal.SIGINT, ctrl_c)
                except ValueError:                                # not the main thread: no Ctrl-C arrives here
                    listen = False
            agent(ctx)
        except (ScheduleRefused, ModelCallRefused, ReadRefused) as exc:
            ended = meter.told(exc)
        except HARD_STOP as exc:
            if self._stopping:
                raise
            name = next(t.__name__ for t in HARD_STOP if issubclass(type(exc), t))
            log.error("schedule %s raised %s, no stop was announced: its own failure", sid, name)
            ended = "run_failed", ""
        except BaseException:
            ended = "run_failed", ""
        finally:
            if listen:
                signal.signal(signal.SIGINT, signal.default_int_handler)
        if meter.interrupted:
            log.error("Ctrl-C while schedule %s ran: the program stops, and no further run starts here", sid)
            raise KeyboardInterrupt
        if ended is not None:
            raise ScheduleRefused(*ended)

    def _run(self, sid: str, times: _TickTime, agent, begun: dict):
        now = times.start
        with self._lock:
            sch, _ = self._due(sid, now)
        if sch is None:
            return None
        gate = RunGate(self._kill, sch.tenant_id, gateway_agent_id(sid))
        stop = gate.check(now)                                    # outside the lock: a slow store holds up no change
        refusal, ceiling = self._owner_now(sch) if stop is None else (None, None)
        with self._lock:
            sch, slot, why = self._claim(sch, now, stop, refusal)
            if sch is None:
                return None
            run_id = _run_id(sch, slot)
            if why is not None:
                why, extra = why if isinstance(why, tuple) else (why, {})
                extra = {"detail": extra} if extra else {}
                if why in ("owner_permission_lost", "budget_exhausted"):
                    self._suspend(sid, why)       # paused until the owner resumes (ALP-026, ALP-033, Q-598)
                kind = "agent.budget_exceeded" if why == "budget_exhausted" else "agent.run_refused"
                if why == "budget_exhausted":
                    extra["budget_kind"] = "period"                                      # registry field name
                if stop is not None:                                                     # not a budget path
                    self._audit(kind, sch, None, run_id=run_id, slot=slot, code=why, **extra)
                else:
                    self._audit(kind, sch, None, run_id=run_id, slot=slot, code=why, scope="period",
                                spent=self._spent(_owner(sch), now), **extra)
                return RunRecord(run_id, sid, slot, "refused", why, extra.get("detail", ""))
        meter, drafts, cost, desk = None, [], 0, None
        kinds = self._own_drafts or frozenset(sch.tools)
        try:
            self._check_tools(sch)
            principal = {"service": "operate", "tenant_id": sch.tenant_id, "actor_kind": "agent",
                         "actor_id": gateway_agent_id(sid), "role_ids": [sch.agent_role], "on_behalf_of": sch.owner_id,
                         "agent_id": gateway_agent_id(sid), "run_id": run_id, "thread_id": run_id,
                         "tool_grant": list(sch.tools), "grant_max_data_class": ceiling}
            try:
                check_market(self._market_for(sch.tenant_id))     # OPR-026: before any model port exists
            except MarketRefused as exc:
                raise ScheduleRefused(exc.reason) from None
            except Exception as exc:
                raise ScheduleRefused("market_unknown") from exc
            start = times.read()                                  # the deadline counts from this run's claim
            if start is None:
                raise ScheduleRefused("clock_fault")
            _refuse_if_stopped(gate, start)                       # switched off since the claim: no port is made
            try:
                port = self._factory(copy.deepcopy(principal), {"run": sch.run_cap})
            except Exception as exc:
                raise ScheduleRefused("platform_unavailable") from exc
            if getattr(port, "principal", {}).get("tenant_id") != sch.tenant_id:
                raise ScheduleRefused("tenant_mismatch")
            if "tenant" not in tuple(getattr(port, "layers", ())) or "run" not in tuple(getattr(port, "layers", ())):
                raise ScheduleRefused("tenant_budget_missing")
            meter = _Meter(port, sch, run_id, times, start, gate)
            begun[run_id] = sch, meter, gate
            desk = self._open_reads(principal)
            meter.check_step()                                    # switched off meanwhile: the run never starts
            self._audit("agent.run_started", sch, None, meter, run_id=run_id, slot=slot)
            caller = {k: principal[k] for k in ("tenant_id", "actor_kind", "actor_id", "role_ids", "on_behalf_of",
                                                "agent_id", "run_id", "thread_id")} | {"correlation_id": run_id}

            def draft(tool, args):
                tool, args = _plain([tool, args])                 # first: no name or value of the agent's own making
                meter.check_step()
                if not isinstance(tool, str) or tool not in kinds:
                    raise meter.refuse("tool_not_allowed")
                meter.keep(drafts, {"tool": tool, "args": args, "tainted": True})
            token = secrets.token_hex(16)
            _RUNS[token] = {"caller": caller, "complete": meter.complete, "draft": draft,
                            "read": lambda tool, args: meter.read(desk, sch.tools, tool, args)}
            try:
                self._run_agent(agent, RunContext(run_id, *_ctx_functions(token)), meter, sid)
            finally:
                _RUNS.pop(token, None)
                meter.close()                                     # first: the end of the run is judged on what is there
            meter.check_deadline()
            self._check_tools(sch)                                # re-check every draft at the end, too
            self._check_owner(sch, ceiling)
            meter.check_step()                                    # stopped mid-run: no drafts reach the queue
            with self._lock:                                      # after the lookup, which may have waited
                changed = self._changed(sch)
            if changed:
                raise ScheduleRefused("schedule_changed")
            if any(not isinstance(d, dict) or d.get("tool") not in kinds for d in drafts):
                raise ScheduleRefused("tool_not_allowed")
            final = tuple({"tool": d["tool"], "args": d.get("args"), "tainted": True} for d in drafts)
            cost = meter.settled()
            for d in final:
                self._audit("agent.tool_proposed", sch, None, meter, run_id=run_id, slot=slot, tool=d["tool"], tainted=True)
            self._audit("agent.run_completed", sch, None, meter, run_id=run_id, slot=slot, cost=cost, drafts=len(final),
                        overrun=cost > sch.run_cap, tainted=True)
            with self._lock:
                self._fails.pop(sid, None)
            return RunRecord(run_id, sid, slot, "completed", cost=cost, drafts=final)
        except BaseException as exc:                              # fail closed: drafts discarded, spend settled
            interrupted = "interrupted" if isinstance(exc, HARD_STOP) else ""    # for the host to count (ADR item 7)
            code, detail = (exc.code, exc.detail) if isinstance(exc, ScheduleRefused) else ("run_failed", interrupted)
            cut_off = None                                        # the stop signal that ended the look below
            if meter is not None and gate.stop is None and not isinstance(exc, HARD_STOP):
                try:
                    gate.check(now)                               # stopped since the last step that asked (ALP-025)
                except BaseException as signalled:                # a stop signal meanwhile: record the end first
                    cut_off = signalled
            if gate.stop is not None:                             # whatever the agent raised after it was stopped
                code, detail = gate.stop
            elif meter is not None and meter.over is not None:    # the same for a wrong time
                code, detail = meter.over, interrupted
            cost = meter.settled() if meter is not None else 0
            try:
                self._audit("agent.run_failed", sch, None, meter, run_id=run_id, slot=slot, code=code, detail=detail,
                            cost=cost)
            except ScheduleRefused:
                log.error("run %s failed and its failure was not audited", run_id)
                code, detail = "audit_unavailable", code
            with self._lock:
                # outages, timeouts, refusals and stop signals never count
                if code in SELF_CAUSED and cut_off is None and not isinstance(exc, HARD_STOP):
                    self._fails[sid] = self._fails.get(sid, 0) + 1
                if self._fails.get(sid, 0) >= MAX_FAILURES and self._s[sid].active:
                    try:
                        self._suspend(sid, "repeated_failures")
                    except ScheduleRefused:
                        log.error("schedule %s suspended without an audit record", sid)
            if cut_off is not None:
                raise cut_off
            if isinstance(exc, HARD_STOP):
                raise
            return RunRecord(run_id, sid, slot, "failed", code, detail, cost)
        finally:
            if meter is not None and cost == 0:
                cost = meter.settled()
            at, stop = self._settled_at(times, meter)
            with self._lock:
                self._ledger.setdefault(_owner(sch), []).append((at, max(0, cost)))  # the slot number is only the run identity
                self._held.pop(sid, None)
                self._inflight.discard(sid)
            if desk is not None:
                try:
                    desk.close()
                except Exception as exc:                          # the run stands; the port keeps what it reserved
                    log.error("run %s: its reads were not closed: %s", run_id, type(exc).__name__)
            if stop is not None:
                raise stop
