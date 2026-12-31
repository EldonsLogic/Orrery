"""Scheduled agents with budgets (OPR-013; ADR-0064 and ADR-0167, both Proposed). Deterministic, port-based, no host.

A schedule belongs to one tenant and one owner, both from the verified principal; its agent role must be one of the
owner's own roles, and its tools must be on that role's agent menu (`allowlist.resolve_allowlist`) and pass the
draft-only rule. At run time the owner's roles and the tools are re-checked: losing the role suspends (ALP-026), and
every pause and the end of every run queue a notice (`admin_notice`), sent with the store free, retried with back-off.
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
Drafts are re-checked and marked tainted, their arguments kept as plain JSON values; the owner's role is looked up once
more before they are handed over; nothing executes; no ledger, stock,
tax, e-invoice or payroll write is a schedulable tool.
Budget: the run cap is held against the schedule's trailing window before the run and is the `run` layer of the PLT-026
port, which must also carry a `tenant` layer; after the run the hold settles to the metered cost, never below zero and
at the full hold when the cost cannot be attributed. While that cost cannot be read, no model is called and an agent that
needs one does not run; after a call whose cost cannot be read, however it ended, or whether it ended at all, not before
that cost is there or a person starts the agent (Q-599). A run that is lost with its process costs its whole hold and
leaves no such note, so one more call may go out after it. A run has one model call out at a time.
Any error fails closed. Every change, refusal and run is audited.
State: everything that must outlive a run is in the store (`schedule_store`), which several workers may share. A slot is
claimed, its cap held and its run opened in one transaction, so it runs once; a run that nobody settled in time costs its
whole hold. Nothing outside is asked inside a transaction: owner, tools and classes are looked up before it, the audit
written before a change and after a claim.
This is defence in depth inside one process, not a sandbox: agent code is platform code, never model output."""
from __future__ import annotations

import copy
import json
import logging
import re
import secrets
import signal
import threading
import time
import weakref
from contextlib import contextmanager
from datetime import datetime, timezone
from dataclasses import dataclass, replace

from . import authority as A
from .admin_notice import COST_UNKNOWN, AgentNotice, NoTenantAdmins, notice_for
from .allowlist import resolve_allowlist
from .kill_switch import RunGate
from .limited import Limited, NotAsked
from .model_call_fake import DATA_CLASSES, REF_TRUST, ModelCallRefused, content_hash
from .redact import verify_redacted
from .schedule_store import MAX_PERIOD_S, DamagedRow, Kept, Schedule, ScheduleStore, StoreUnavailable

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
MIN_CADENCE_S, MIN_PERIOD_S = 300, 86400  # MAX_PERIOD_S (366 days) is the store's: it forgets older spend
MAX_CAP = 50_000_000                    # micro-USD (USD 50): per run, and per owner over the window (>= a day)
MAX_SCHEDULES_PER_OWNER = 10            # active schedules
MAX_RUN_S = 600                         # wall clock per run
LOST_AFTER_S = 300                      # after a run's deadline: not settled by then, its worker is gone
MAX_STEP_S = 31 * 86400                 # a larger forward gap is a fresh start (ledger shifted, nothing caught up)
REBASE_AFTER = 3                        # consecutive, mutually consistent backward readings before a rebase
MAX_EPOCH_S = 4_102_444_800             # 2100-01-01: a larger reading is a clock fault
MAX_DRAFTS = 50                         # proposals per run (keeps the review queue reviewable)
NOTICE_BASE_S, NOTICE_MAX_BACKOFF_S = 300, 86400  # notice retry: doubling from 5 minutes, at most a day apart
TELL_AGAIN_S = 20 * 3600                # an owner hears the same end of a run once a day (a daily run may come early)
LIMITS = frozenset({"run_cap_reached", "run_cap_exceeded", "daily_cap_reached", "budget_refused"})  # details of port_refused
MAY_NOT = {("kill_switch_engaged", "engaged"): "run_off", ("market_not_approved", ""): "run_not_in_country",
           **dict.fromkeys([("grant_not_active", "missing"), ("grant_not_active", "revoked"), ("grant_not_active", "expired"),
                            ("data_class_missing", "owner")], "run_not_allowed")}      # of a run that did not start
NOTICE_PASS_S = 2.0                     # wall-clock budget for sending notices in one tick (slow channels wait)
AUDIT_TIMEOUT_S = 2.0                   # for one record on its way into the audit, as for a look into a store
NOTIFY_TIMEOUT_S = 10.0                 # for one notice: longer than the two looks and the record of `AppNotifier` take
NO_COST = ("platform_unavailable", "cost_unreadable")    # no way to read what a model call of this run costs (Q-599)
CALL_OPEN = ("run_failed", "model_call_open")            # an agent asked its model again before it had an answer
ACT_S = 0.5                             # keeping a run's drafts holds the store; it is memory work, so this is long
DAMAGED = "store_damaged"               # detail of platform_unavailable: a row of that company cannot be read
MAX_FAILURES = 3                        # consecutive self-caused failed runs before the schedule is suspended
MAX_INTERRUPTED = 3                     # consecutive runs that ended with their process: from here on each is an alert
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
_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}")  # names a record of our own audit, never a text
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


RUN_ENDS = {"kill_switch_engaged": "killed", "grant_not_active": "revoked"}         # what identity keeps for the rest: failed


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
    tenant_id: str = ""


def _run_id(sch, slot: int) -> str:
    return f"srun_{sch.id}_v{sch.version}_{slot}"


def _owner(sch) -> tuple:
    return (sch.tenant_id, sch.owner_id)


def _notice_wait(attempts: int) -> int:
    return min(NOTICE_BASE_S * 2 ** min(attempts, 20), NOTICE_MAX_BACKOFF_S)


def _slot_at(sch, now) -> int:
    return int((now - sch.start_at) // sch.cadence_s) if now >= sch.start_at else -1


def _time(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= MAX_EPOCH_S      # nan compares False


def _int(v, lo, hi) -> bool:
    return type(v) is int and lo <= v <= hi


class _TickTime:
    """The clock as one tick reads it, for all of its runs. Every usable reading counts, whoever took it. One that is
    earlier than another means the clock was set back, nobody knows by how much: from then on this tick has no time."""

    def __init__(self, clock, start):
        self._clock, self.start, self.latest, self.went_back = clock, start, start, False
        # An agent may take steps from several threads. The lock lets its own thread in again: while the host's clock runs,
        # Python may drop an object of the agent, and the `__del__` of that object may take a step.
        self._turn = threading.RLock()

    def read(self):
        """The time now, or None when it is unknown."""
        with self._turn:
            before = self.latest                                  # a reading from inside this one is later than it
            try:
                t = self._clock()
                if not _time(t):
                    return None
            except Exception:
                return None
            self.went_back = self.went_back or t < before
            self.latest = max(self.latest, t)
            return None if self.went_back else t


class _Meter:
    """Private wrapper around the port: forces taint, attributes committed cost to this run, enforces the deadline and
    the kill switch. A run is open until its agent has returned: work the agent left running gets no draft and no model
    call through after that. `_door` guards this and is held for these few lines only, never while something that may
    hang is asked (the port, the audit, the switch, the clock, what the agent hands over). It lets its own thread in
    again: Python may drop an object of the agent there, and the `__del__` of that object may take a step."""

    def __init__(self, port, sch: Schedule, run_id: str, times: _TickTime, began, gate: RunGate, owed: tuple | None = None):
        self._port, self._sch, self._run_id, self._times = port, sch, run_id, times
        self.deadline, self._gate = began + MAX_RUN_S, gate
        self.cost, self.unattributed, self.calls, self.last_trace = 0, False, 0, None
        self.over: str | None = None                              # the code of the first wrong time
        self.blind = False                                        # the cost of a model call cannot be read: final too
        self.owed, self._read, self._unread = owed, 0, 0          # see `_still_owed`; costs of this run, read and not
        self._told: dict = {}                                     # id of a step's refusal -> (weak ref, code, detail)
        self._door, self._closed = threading.RLock(), False
        self._calling = self._out = False                         # a model call is under way; it has gone out as well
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
        """Around every step of the run: in time, neither switched off nor without a good grant right now, and what its
        model calls cost can be read."""
        _refuse_if_stopped(self._gate, self.check_deadline())
        self._refuse_if_blind()

    def _refuse_if_blind(self) -> None:
        if self.blind:
            raise self._tell(ScheduleRefused(*NO_COST), *NO_COST)

    def _refuse_if_over(self) -> None:
        """Under the door, the last thing before a step takes effect."""
        if self._closed or self.interrupted:
            raise self.refuse("run_failed")

    def close(self) -> None:
        """The agent has returned. A call still out may hang, so nobody waits for it: what it costs is not known, so the
        run settles at the full hold and ends like any other whose cost cannot be read (`_attribute`)."""
        with self._door:
            self._closed = True
            if self._out:
                self.unattributed = self.blind = True
                self.owed = self._run_id, self._read + self._unread + 1

    def keep(self, drafts: list, draft: dict) -> None:
        with self._door:
            self._refuse_if_over()
            if len(drafts) >= MAX_DRAFTS:
                raise ScheduleRefused("run_failed", "too many drafts")
            drafts.append(draft)

    def complete(self, request: dict) -> dict:
        """One at a time in a run: only then is a new cost in the feed that of the call that just ended. Another one
        meanwhile is refused, and nobody waits, because the first may hang; the agent may catch that and go on."""
        request = _mask_blocks(_plain(dict(request, thread_tainted=True)))   # unreadable: the agent's own failure
        self.check_step()                                         # after it: reading the request may take long (D-6)
        with self._door:
            self._refuse_if_over()
            if self._calling:
                raise self._tell(ScheduleRefused(*CALL_OPEN), *CALL_OPEN)
            self._calling = True
        try:
            reply = self._call(request)
        finally:
            with self._door:
                self._calling = False
        self.check_step()                                         # stopped during the call: the reply is not handed over
        return reply

    def _call(self, request: dict) -> dict:
        before, charged = self._seen(), True                      # also when it breaks off: it may have been sent
        self.blind = self.blind or before is None or self._still_owed()      # then no call goes out
        self._refuse_if_blind()
        with self._door:
            self._refuse_if_over()
            self.calls += 1
            self._out = True
        try:
            reply = copy.deepcopy(self._port.complete(request))   # one given before is not charged again (model-call 2.1)
            charged = not (isinstance(reply, dict) and reply.get("replayed") is True)
            return reply
        except ModelCallRefused as exc:
            charged = not exc.reservation_released
            used_up = exc.code != "budget_refused" or exc.reason == "exceeded"      # else the budget could not be read
            raise self._tell(exc, "port_refused", exc.code if used_up else "budget_unavailable")
        except Exception as exc:                                  # the port failed, not the schedule
            raise self.refuse("platform_unavailable") from exc
        finally:
            self._attribute(before, charged)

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

    def _usage(self, run_id: str, since: int = 0) -> tuple:
        """(the meter.ai_usage events of this tenant and that run, their costs)."""
        new = [e for e in self._port.events[since:] if isinstance(e, dict) and e.get("type") == "meter.ai_usage"
               and e.get("tenant_id") == self._sch.tenant_id and e.get("correlation_id") == run_id]
        return new, [e["data"]["cost_micro_usd"] for e in new]

    def _still_owed(self) -> bool:
        """An earlier run of this agent made a call whose cost never appeared, and it has not appeared since: a feed that
        can be read and stays silent is found out by a paid call only, so there is one, and not one in every slot."""
        if self.owed is None:
            return False
        try:
            run_id, needed = self.owed
            costs = self._usage(run_id)[1]
            if len(costs) >= needed and all(_int(c, 0, MAX_CAP) for c in costs):
                self.owed = None
        except Exception:
            log.error("schedule %s: a cost that is still owed could not be looked for", self._sch.id)
        return self.owed is not None

    def _attribute(self, before, charged: bool) -> None:
        """Only events that are new since the call began, with an int cost >= 0. A cost that is not known settles at the
        full hold (F1, F6). It is known when the feed has it, or when the port says that nothing was charged. Else this was
        the last step of the run and the last call of this agent (see `_still_owed`), however the call ended: with an
        answer, refused or broken off. A feed that cannot be read ends the run in any case."""
        try:
            (new, costs), broken = self._usage(self._run_id, before), False
        except Exception:
            new, costs, broken = [], [], True
        good = [c for c in costs if _int(c, 0, MAX_CAP)]
        owes = len(good) < len(costs) or charged and not costs    # a broken feed has none
        with self._door:                                          # the agent may have returned meanwhile (`close`)
            self._out = False                                     # only now: its cost is booked
            self.cost += sum(good)
            self._read += len(good)
            self.unattributed = self.unattributed or broken or owes
            self.blind = self.blind or broken or owes
            if owes:
                self._unread += 1
                self.owed = self._run_id, self._read + self._unread
            elif self._closed and not broken:
                self.owed = None                                  # late, and what it cost is known all the same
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
    seconds; `emit(record)` is the audit sink, called from another thread each time (`audit`); `market_for(tenant)`
    gives the tenant's market from a trusted store (required: there is no default, so a host cannot forget the OPR-026
    market check); `agent_classes(tenant, role)` gives the `data_classes` of the definition of the agent with that role and
    `person_class(tenant, user)` the highest class that person may read now, both from trusted stores and required too;
    `notifier.notify(notice)` tells the tenant's admins that a schedule was suspended (ALP-026). With no notifier, notices stay pending (logged once).
    `kill_switch` (`engaged` and `grant`, by tenant and agent) is required: a due slot of an agent that is killed or has
    no good grant is dropped, never deferred (ALP-025), and a stop seen during a run, or before `tick` returns,
    discards its drafts; anything but `False` counts as engaged.
    `tool_port(principal)` opens the run's reads and gives a session with `read(tool, args)` and `close()`; without one
    nothing can be read. `own_drafts` names draft kinds that are no tool call: an agent with such kinds drafts them only.
    A host with a signal handler of its own calls `announce_stop` in it before it raises; Python's own Ctrl-C is
    announced here. Any other stop signal (`HARD_STOP`) that leaves an agent is that agent's failure.
    `store` keeps the state and may be shared with other workers. It is required: a host that wants one that is gone with
    its process says so itself (`ScheduleStore.in_memory()`).
    `operator(session, tenant, owner)` checks that one of our staff is signed in and may reset that owner's window now. It
    writes who and why to our own audit and gives the reference of that record; it raises or gives None for anybody else,
    and without it nobody may. One approval, one reset: no list of used references is kept here, so it gives each once.
    `on_alert(name, tenant, schedule)` is for our own alerting; it must not block.
    `runs` (`run_identity.RunIdentity`) registers each run with identity, for agent run tokens (PLT-056). None, the
    default, is off: nothing is registered and no token can be had. With it a run that cannot be registered does not start."""

    def __init__(self, tool_defs, roles_of, port_factory, clock, emit, *, market_for, agent_classes, person_class,
                 kill_switch, store, notifier=None, tool_port=None, own_drafts=frozenset(), operator=None, on_alert=None, runs=None):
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
        self._notifier, self._operator, self._on_alert = notifier, operator, on_alert
        self._runs, self._sweep_failed = runs, False
        self._post_left, self._post_failed = 0.0, set()           # of this tick: seconds for notices, tenants that failed
        self._defs, self._roles_of, self._factory = tool_defs, roles_of, port_factory
        self._market_for, self._agent_classes, self._person_class = market_for, agent_classes, person_class
        self._clock, self._emit = clock, emit
        self._sink, self._channel = Limited(AUDIT_TIMEOUT_S), Limited(NOTIFY_TIMEOUT_S)
        self._audit_down: set = set()                             # companies whose audit gives no answer: we are told once
        if not isinstance(store, ScheduleStore):
            raise TypeError("store must be a ScheduleStore")
        self._store = store
        self._mine: dict = {}         # (tenant, run id) -> schedule id, of the runs open in this process: they are not lost
        self.silent: set = set()      # tenants whose switch or grant gave no answer in this tick; the host shares it
        self._damaged: set = set()    # (tenant, schedule) with a row that cannot be read: the tenant runs nothing
        self._not_audited: set = set()                            # those of them that its audit has not got yet
        self._unread: set = set()     # (tenant, owner) with an amount that cannot be read: the owner's agents run nothing
        self._last_now = None         # the last accepted reading, as this process last saw it (for the audit)
        self._stopping = False

    @contextmanager
    def _tx(self, write: bool = True):
        """One transaction of the store. When it cannot be used, nothing runs and nothing changes."""
        try:
            with self._store.tx(write) as db:
                yield db
        except StoreUnavailable as exc:
            log.error("the schedule store cannot be used: %s", exc)
            raise ScheduleRefused("platform_unavailable", DAMAGED if isinstance(exc, DamagedRow) else "") from exc

    @property
    def lasting(self) -> bool:
        """Whether what it remembers outlives this process."""
        return self._store.lasting

    def open_runs(self) -> tuple:
        """(tenant, schedule id) of the runs open in this process, for the host's watchdog."""
        return tuple((tenant_id, sid) for (tenant_id, _), sid in self._mine.copy().items())

    def announce_stop(self) -> None:
        """For the host's signal handler, before it raises (it takes no lock): the program is stopping. No further run
        starts here, and a stop signal that ends the open run does not count against its schedule."""
        self._stopping = True

    # -- schedule changes -------------------------------------------------------------------------------------------
    def _change(self, who, sid, type_: str, plan) -> Schedule:
        """`plan(db)` gives the schedule as it would be and what the audit adds. It is worked out, checked and audited
        with the store free, then worked out again and written in one transaction: no audit, no change, and a change
        that came in between refuses this one. Every refusal is audited (ADR-0064 item 8), also the one for want of an
        audit: its record follows that of the change, should the audit write that one after all (ADR-0173 item 9)."""
        try:
            with self._tx(write=False) as db:
                self._last_now, _ = db.clock()
                sch, said = plan(db)
            stop = type_ == "agent.schedule_disabled"
            if not stop:
                self._check(who, sch)
            self._audit(type_, sch, who, **said)
            with self._tx() as db:
                now = plan(db)[0]
                if now != sch and not stop:                       # a stop holds, whatever was edited meanwhile
                    raise ScheduleRefused("schedule_changed")
                old, sch = db.get(sch.tenant_id, sch.id), now
                db.put(sch)
                if {"cadence_s", "start_at"} & set(said.get("changed_fields", ())):
                    self._rekey(db, old, sch)
                if sch.active:                                    # the longest window ever set, until an operator resets it
                    db.set_window(*_owner(sch), max(db.window(*_owner(sch)) or 0, sch.period_s))
                if type_ == "agent.schedule_resumed":
                    db.set_fails(sch, 0)
                    db.set_owed(sch, None)                        # a person starts it again: one more call may go out
        except ScheduleRefused as exc:
            self._refused_change(who, sid, type_, exc)
            raise
        return sch

    @staticmethod
    def _room(db, who: Principal) -> None:
        if sum(k.sch.active for k in db.of_owner(who.tenant_id, who.user_id)) >= MAX_SCHEDULES_PER_OWNER:
            raise ScheduleRefused("schedule_limit")

    def create(self, who: Principal, *, tenant_id=None, owner_id=None, **spec) -> Schedule:
        sid = f"sch_{secrets.token_hex(8)}"

        def plan(db):
            if tenant_id is not None and tenant_id != who.tenant_id:
                raise ScheduleRefused("tenant_mismatch")
            if owner_id is not None and owner_id != who.user_id:
                raise ScheduleRefused("owner_mismatch")
            if set(spec) != set(FIELDS):
                raise ScheduleRefused("invalid_schedule")
            self._room(db, who)
            return Schedule(sid, who.tenant_id, who.user_id, **spec), {}
        return self._change(who, sid, "agent.schedule_created", plan)

    def update(self, who: Principal, schedule_id: str, **changes) -> Schedule:
        def plan(db):
            if not changes or not set(changes) <= set(FIELDS):
                raise ScheduleRefused("invalid_schedule")
            old = self._get(db, who, schedule_id).sch
            return replace(old, version=old.version + 1, **changes), {
                "changed_fields": sorted(k for k in changes if changes[k] != getattr(old, k))}
        return self._change(who, schedule_id, "agent.schedule_updated", plan)

    def disable(self, who: Principal, schedule_id: str) -> Schedule:
        return self._change(who, schedule_id, "agent.schedule_disabled",
                            lambda db: (replace(self._get(db, who, schedule_id).sch, active=False), {}))

    def get_for_reading(self, who: Principal, schedule_id: str) -> Schedule:
        """Their schedule, when they may now read what its runs left: both the role and the data class are looked up."""
        sch = self.get(who, schedule_id)
        refusal, _ = self._owner_now(sch)
        if refusal is not None:
            raise ScheduleRefused(*(refusal if isinstance(refusal, tuple) else (refusal,)))
        return sch

    def resume(self, who: Principal, schedule_id: str) -> Schedule:
        """The owner re-activates a suspended or disabled schedule; the owner's spend ledger is kept."""
        def plan(db):
            old = self._get(db, who, schedule_id).sch
            if old.active:
                raise ScheduleRefused("already_active")           # resume never resets a running schedule's count
            self._room(db, who)
            spent = db.spent(*_owner(old), db.clock()[0], old.period_s)      # over the window that it brings back
            if spent + db.held(*_owner(old)) + old.run_cap > old.period_cap:
                raise ScheduleRefused("budget_exhausted")         # still exhausted: stays paused (Q-598)
            return replace(old, active=True, version=old.version + 1), {"spent": spent}
        return self._change(who, schedule_id, "agent.schedule_resumed", plan)

    @staticmethod
    def _get(db, who: Principal, schedule_id: str) -> Kept:
        if not isinstance(who, Principal):
            raise ScheduleRefused("role_escalation", "malformed principal")
        kept = db.get(who.tenant_id, schedule_id) if isinstance(schedule_id, str) else None
        if kept is None:
            raise ScheduleRefused("not_found")                    # no cross-tenant existence oracle
        if kept.sch.owner_id != who.user_id:
            raise ScheduleRefused("owner_mismatch")
        return kept

    def get(self, who: Principal, schedule_id: str) -> Schedule:
        with self._tx(write=False) as db:
            return self._get(db, who, schedule_id).sch

    def period_spent(self, who: Principal, schedule_id: str) -> int:
        """The owner's spend over the window: one ledger for all of that owner's schedules."""
        with self._tx(write=False) as db:
            return db.spent(*_owner(self._get(db, who, schedule_id).sch), db.clock()[0])

    def period_held(self, who: Principal, schedule_id: str) -> int:
        with self._tx(write=False) as db:
            return db.held(*_owner(self._get(db, who, schedule_id).sch))

    @staticmethod
    def _rekey(db, old: Kept, sch: Schedule) -> None:
        """A new cadence or start changes what a slot number means: the old mark would hide runs for months. Re-key
        it to the slot, under the new timing, of the moment the last slot was claimed (no repeat, no gap)."""
        db.mark(sch, -1 if old.claimed_at is None else _slot_at(sch, old.claimed_at), old.claimed_at)

    def reset_window(self, session, tenant_id: str, owner_id: str) -> int:
        """Our support shortens an owner's spend window again (Q-664, ADR-0167): to the longest `period_s` among the
        schedules that are on, at least a day. Nothing spent is erased. What a wrong clock dated ahead of now counts
        from now on, and a slot mark ahead of now goes back to now, never to a slot that has run. The company's audit gets it
        before it is done, with the reference of our own record and no staff id; no audit, no reset. When the reset then
        fails, the same audit gets that too, under the same reference. "Now" is read here, and a clock that is earlier than
        the last tick saw it is refused (`clock_fault`): one of the two is wrong, and a tick finds out which. Returns the
        window in seconds."""
        if not all(isinstance(v, str) and v for v in (tenant_id, owner_id)):
            raise ScheduleRefused("not_found")
        try:
            ref = self._operator(session, tenant_id, owner_id) if self._operator is not None else None
        except Exception as exc:
            log.error("the operator of a window reset could not be checked: %s", type(exc).__name__)
            ref = None
        if not (isinstance(ref, str) and _REF.fullmatch(ref)):
            log.warning("a window reset was refused: nobody who may do it")
            raise ScheduleRefused("role_escalation")

        def plan(db):
            before = db.window(tenant_id, owner_id)
            if before is None:
                raise ScheduleRefused("not_found")
            on = [k.sch.period_s for k in db.of_owner(tenant_id, owner_id) if k.sch.active]
            return before, max([MIN_PERIOD_S, *on])
        with self._tx(write=False) as db:
            last, _ = db.clock()
            before, after = plan(db)
        now = self._reading()                                     # read after `last`, so an earlier one is a wrong clock
        if now is None or now < (last or 0):
            raise ScheduleRefused("clock_fault")
        try:
            self._record("agent.spend_window_reset", tenant_id, None, {
                "owner_id": owner_id, "audit_ref": ref, "window_before_s": before, "window_after_s": after, "at": now})
            with self._tx() as db:
                if plan(db) != (before, after):
                    raise ScheduleRefused("schedule_changed")
                db.set_window(tenant_id, owner_id, after)
                db.spend_not_after(tenant_id, owner_id, now)
                for k in db.of_owner(tenant_id, owner_id):
                    if (k.claimed_at or 0) > now or k.last_slot > _slot_at(k.sch, now):
                        db.put(replace(k.sch, version=k.sch.version + 1))          # so that no run id is used twice
                        db.mark(k.sch, _slot_at(k.sch, now), min(k.claimed_at or now, now))
        except ScheduleRefused as exc:
            try:
                self._record("agent.schedule_change_refused", tenant_id, None,
                             {"owner_id": owner_id, "audit_ref": ref, "change": "agent.spend_window_reset",
                              "code": exc.code, "at": now}, later=True)
            except ScheduleRefused:
                log.error("the window reset %s did not happen, and that was not audited: %s", ref, exc.code)
            raise
        return after

    def _reading(self):
        """The time now, or None when the clock gives none."""
        try:
            t = self._clock()
            return t if _time(t) else None
        except Exception:
            return None

    def _check(self, who: Principal, s: Schedule) -> None:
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

    def _record(self, type_: str, tenant_id, subject, data: dict, trace=None, later: bool = False) -> None:
        rec = {"type": type_, "tenant_id": tenant_id, "subject": subject, "data": data}
        if trace is not None:
            rec["trace"] = trace
        try:
            self.audit(rec, later=later)
        except Exception as exc:                                  # no audit, no change and no run
            raise ScheduleRefused("audit_unavailable") from exc

    def audit(self, record: dict, *, later: bool = False) -> None:
        """The only way to the audit sink, also for the records of the host and of its notifier. It raises when the record
        was not written, so that what it was for does not happen. A sink that hangs is given up after AUDIT_TIMEOUT_S, and
        until it is back and what waited for it is written, that company's records are refused at once (`Limited`). Each
        such record is in our log, and we are alerted once until the sink takes a record of that company again: ids only.
        One that was given up may still be written later: it carries the id of its run or notice, like the next try, and
        nothing here counts it.
        `later`: the record says what has happened, and nobody tries it again. When it did not go out it is written as
        soon as the late one is back, after it (`Limited.later`); it raises all the same."""
        tenant_id, sid = record["tenant_id"], record["subject"]
        try:
            self._sink.call(tenant_id, self._emit, record)
        except TimeoutError as exc:
            log.error("a record was not written in time: type=%s tenant=%s schedule=%s", record["type"], tenant_id, sid)
            if later and isinstance(exc, NotAsked) and not self._sink.later(tenant_id, self._emit, record):
                log.error("and it cannot be kept for later: type=%s tenant=%s schedule=%s", record["type"], tenant_id, sid)
            if tenant_id not in self._audit_down and self._alert("audit_no_answer", tenant_id, sid):
                self._audit_down.add(tenant_id)
            raise
        self._audit_down.discard(tenant_id)

    def _audit(self, type_: str, sch: Schedule, who: Principal | None, _meter=None, _later=False, **data) -> None:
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
            "run_cap": sch.run_cap, "period_cap": sch.period_cap, "cadence_s": sch.cadence_s, **data}, trace, _later)

    def _refused_change(self, who, schedule_id, change: str, exc: ScheduleRefused) -> None:
        if not isinstance(who, Principal):
            return
        try:
            self._record("agent.schedule_change_refused", who.tenant_id, schedule_id,
                         {"actor_id": who.user_id, "change": change, "code": exc.code, "at": self._last_now}, later=True)
        except ScheduleRefused:
            log.error("schedule change refusal not audited: %s", exc.code)

    # -- runs -------------------------------------------------------------------------------------------------------
    def tick(self, agent, hand_over=None) -> list:
        """Runs what is due. `hand_over(record)` is the host's: it puts the drafts of a run away and gives (how many it
        kept, why not all of it went well or "", the detail), which is what the owner is told."""
        with self._sink.round():
            return self._tick(agent, hand_over)

    def _tick(self, agent, hand_over) -> list:
        if self._stopping:                                        # an empty list would read as "nothing was due"
            raise ScheduleRefused("platform_unavailable", "stopping")
        known = self._damaged
        with self._tx() as db:
            now = self._clock()                                   # inside: workers read the time one after the other
            told, due, lost = self._accept(db, now)
        for type_, last in told:
            self._clock_event(type_, last)
        if told and told[0][0] == "agent.scheduler_clock_fault":
            raise ScheduleRefused("clock_fault")
        self._last_now, self._post_left, self._post_failed, self.silent = now, NOTICE_PASS_S, set(), set()
        self._tell_damaged(self._damaged - known)
        if due is None:                                           # the clock was only followed back
            return []
        self._tell_lost(lost)
        self._sweep_runs()
        out, begun, times = [], {}, _TickTime(self._clock, now)   # begun: run id -> (schedule, meter, gate)
        cut = None                                                # the stop signal that ended the open run
        for sch in due:
            if self._stopping or times.went_back:                 # no time: the slots stay due for the next tick
                break
            try:
                if out:                                           # a pause is told before the next agent starts
                    self._still_here(out, times)
                    self._send_notices(now)
                rec = self._run(sch, times, agent, begun)
            except HARD_STOP as signalled:                        # the others had finished: theirs is handed over first
                cut = signalled
                break
            except Exception as exc:                               # one schedule never ends the tick for others
                log.error("schedule %s failed: %s", sch.id, type(exc).__name__)
                rec = RunRecord(f"srun_{sch.id}_x", sch.id, -1, "failed",
                                exc.code if isinstance(exc, ScheduleRefused) else "run_failed", tenant_id=sch.tenant_id)
            if rec is not None:
                out.append(rec)
        at = -1                                                   # the place in `out` of the run that is handed over
        try:
            if cut is None:
                self._still_here(out, times)
                self._send_notices(now)
            for i, rec in enumerate(out):
                if rec.drafts:
                    out[i] = self._last_look(rec, times, *begun[rec.run_id])
            ready, off = [i for i, rec in enumerate(out) if rec.drafts], {}
            try:                                                  # one look for all: a change came before it or waits
                if ready:
                    with self._tx() as db:
                        off = {i: "schedule_changed" for i in ready if self._changed(db, begun[out[i].run_id][0])}
            except ScheduleRefused as exc:
                off = dict.fromkeys(ready, exc.code)
            for i, code in off.items():
                out[i] = self._withhold(out[i], *begun[out[i].run_id][:2], code)
            for at, rec in enumerate(out):
                self._end(rec, hand_over)
        except HARD_STOP:
            self._left_behind(out, begun, at)
            raise
        if cut is not None:                                       # the notices are kept, and another process sends them
            raise cut
        self._send_notices(now)
        self._hold_back(now)
        return out

    def _left_behind(self, out: list, begun: dict, at: int) -> None:
        """A stop ended the tick before every finished run was handed over. Their drafts are lost, and the audit says so;
        of the one that was being handed over nobody knows here whether the host kept them, so it gives no number."""
        for i, rec in enumerate(out):
            if rec.drafts and i > at:
                self._withhold(rec, *begun[rec.run_id][:2], "run_failed", "interrupted")
            elif rec.drafts and i == at:
                try:
                    self._audit("agent.run_failed", begun[rec.run_id][0], None, begun[rec.run_id][1], _later=True,
                                run_id=rec.run_id, slot=rec.slot, code="run_failed", detail="interrupted")
                except ScheduleRefused:
                    log.error("run %s was cut off while it was handed over, and that was not audited", rec.run_id)

    def _end(self, rec: RunRecord, hand_over) -> None:
        """Hands a run over and queues what its owner is told."""
        drafts, code, detail = len(rec.drafts), rec.code, rec.detail
        if hand_over is not None:
            try:
                drafts, code, detail = hand_over(rec)
            except Exception as exc:
                log.error("run %s was not handed over: %s", rec.run_id, type(exc).__name__)
                drafts, code, detail = 0, "platform_unavailable", ""
        if self._notifier is None or rec.slot < 0 or rec.code == "overlap":
            return
        reason = ("run_drafts" if drafts else "run_done" if not code
                  else "run_capped" if code == "port_refused" and detail in LIMITS else "run_failed")
        if rec.outcome == "refused" or rec.code == "market_not_approved":
            reason = MAY_NOT.get((rec.code, rec.detail), reason)
        try:
            with self._tx() as db:
                if (rec.code, rec.detail) == NO_COST and db.owed(db.get(rec.tenant_id, rec.schedule_id).sch) is not None:
                    reason = COST_UNKNOWN                         # else the feed is down, and it tries again by itself
                self._tell_end(db, rec.tenant_id, rec.schedule_id, rec.run_id, reason, drafts, rec.outcome != "refused")
        except Exception as exc:                                  # what `_settle` queued is sent instead
            log.error("run %s: how it ended was not queued: %s", rec.run_id, type(exc).__name__)

    def _tell_end(self, db, tenant_id: str, schedule_id: str, run_id: str, reason: str, drafts: int, started: bool) -> None:
        kept = db.get(tenant_id, schedule_id)
        db.end_of_run(kept.sch, self._end_notice(kept.sch, run_id, reason, drafts), TELL_AGAIN_S, started)

    def _still_here(self, out: list, times: _TickTime) -> None:
        """This worker will tell how these runs ended, however long the rest of its round takes: nobody else does."""
        if self._notifier is None or (at := times.read()) is None:
            return
        try:
            with self._tx() as db:
                for rec in out:
                    db.put_off(rec.tenant_id, f"{rec.run_id}_end", at + MAX_RUN_S + LOST_AFTER_S)
        except ScheduleRefused:                                   # logged by `_tx`: then another worker may tell it too early
            return

    def _end_notice(self, sch: Schedule, run_id: str, reason: str, drafts: int = 0) -> AgentNotice:
        return AgentNotice(f"{run_id}_end", sch.tenant_id, sch.id, sch.owner_id, reason, sch.version, self._last_now,
                           sch.agent_role, drafts)

    def _accept(self, db, now) -> tuple:
        """The reading that starts a tick: (clock events with the last accepted reading, the schedules that are due or
        None when nothing may run, the runs whose worker is gone)."""
        last, backward = db.clock()
        fault = [("agent.scheduler_clock_fault", last)]
        if not _time(now):
            return fault, None, []                                # not stored
        if last is not None and now < last:
            backward = (backward if backward and now >= backward[-1] else []) + [now]
            if len(backward) < REBASE_AFTER:
                db.set_clock(last, backward)
                return fault, None, []
            db.follow_back(now, now + MAX_RUN_S + LOST_AFTER_S)   # the clock is consistently earlier: follow it
            db.set_clock(now, [])
            return [("agent.scheduler_clock_rebase", last)], None, []
        told = []
        if last is not None and now - last > MAX_STEP_S:          # a long gap: fresh start, spend still counts
            told = [("agent.scheduler_clock_gap", last)]
            db.shift(now - last)
        elif last is not None and db.a_window_is_shorter_than(now - last):
            told = [("agent.scheduler_clock_gap", last)]          # spend ages out of an owner's window
        db.set_clock(now, [])
        lost, unclear = db.take_lost(now, LOST_AFTER_S, self._mine)
        on, damaged = db.active()
        self._damaged = unclear | damaged
        return told, [k.sch for k in on if self._due(k, now)[0] is not None], lost

    def _tell_damaged(self, new: set) -> None:
        """Each once, not at every tick: us, and the company's own audit as soon as it takes it."""
        for tenant_id, sid in new:
            self._alert("store_damaged", *(v if isinstance(v, str) else None for v in (tenant_id, sid)))
        self._not_audited |= {d for d in new if isinstance(d[0], str)}
        for tenant_id, sid in sorted(self._not_audited, key=str):
            try:
                self._record("agent.run_refused", tenant_id, sid if isinstance(sid, str) else None,
                             {"code": "platform_unavailable", "detail": DAMAGED, "at": self._last_now})
                self._not_audited.discard((tenant_id, sid))
            except ScheduleRefused:
                log.error("a damaged row was not audited; the next tick tries again")

    def _tell_unread(self, sch: Schedule) -> None:
        """An amount of this owner cannot be read: we are told once, until it can be read again."""
        if _owner(sch) not in self._unread and all(tenant_id != sch.tenant_id for tenant_id, _ in self._damaged):
            self._unread.add(_owner(sch))
            self._alert("store_damaged", sch.tenant_id, sch.id)

    def _tell_lost(self, lost: list) -> None:
        """A run that nobody settled, because its worker stopped in the middle: its hold is booked as spent, its slot
        does not run again, and its schedule is free once its end is audited. Not the agent's failure (ADR item 7)."""
        for run in lost:
            try:
                self._audit("agent.run_failed", run.sch, None, run_id=run.run_id, slot=run.slot, code="run_failed",
                            detail="lost", cost=run.cost)
                with self._tx() as db:
                    db.forget_run(run.sch.tenant_id, run.run_id)
                    if self._notifier is not None:
                        self._tell_end(db, run.sch.tenant_id, run.sch.id, run.run_id, "run_failed", 0, True)
                    in_a_row = db.count_interrupted(run.sch, True)
                self._alert_interrupted(run.sch, in_a_row)
            except ScheduleRefused as exc:                        # a later tick tells it
                log.error("run %s was lost and that was not audited: %s", run.run_id, exc.code)

    def _sweep_runs(self) -> None:
        """Ends the registered runs whose process is gone. When that fails they get no new token either: they are too old."""
        if self._runs is None:
            return
        try:
            self._runs.sweep()
            self._sweep_failed = False
        except Exception as exc:
            log.error("registered runs were not swept: %s", type(exc).__name__)
            if not self._sweep_failed:                            # once, until it works again
                self._sweep_failed = self._alert("run_sweep_failed", None, None)

    def _changed(self, db, sch: Schedule) -> bool:
        """Disabled, suspended or edited since its run was claimed, or damaged."""
        try:
            cur = db.get(sch.tenant_id, sch.id)
        except DamagedRow:
            return True
        return cur is None or not cur.sch.active or cur.sch.version != sch.version

    def unless_changed(self, rec: RunRecord, act):
        """`act()` in one step with every stop, pause and edit of the run's schedule: one that came first refuses it, one
        that comes now waits. For a host that keeps the drafts of a finished run. `act` works in memory only and never
        calls the scheduler: the store is held meanwhile, and after `WAIT_S` the others give up (ADR-0167 item 3). One
        that took longer than `ACT_S` is reported."""
        with self._tx() as db:
            cur = db.get(rec.tenant_id, rec.schedule_id)
            if cur is None or not cur.sch.active or rec.run_id != _run_id(cur.sch, rec.slot):
                raise ScheduleRefused("schedule_changed")
            began = time.monotonic()
            try:
                return act()
            finally:
                if (took := time.monotonic() - began) > ACT_S:
                    log.error("run %s: keeping its drafts held the schedule store for %.1f s", rec.run_id, took)

    def _last_look(self, rec: RunRecord, times: _TickTime, sch: Schedule, meter: _Meter, gate: RunGate) -> RunRecord:
        """A finished run's drafts waited while other schedules ran and notices went out: they are withheld when the
        agent was stopped or lost its grant meanwhile, when the time is unknown, or when the owner no longer has the role or
        the data class the agent works with (their next slot suspends the schedule). The spend stays settled."""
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
            self._audit("agent.run_failed", sch, None, meter, _later=True, run_id=rec.run_id, slot=rec.slot, code=code,
                        detail=detail, withheld=len(rec.drafts))
        except ScheduleRefused:
            log.error("run %s: its drafts were withheld and that was not audited", rec.run_id)
            code, detail = "audit_unavailable", code
        return replace(rec, outcome="failed", code=code, detail=detail, drafts=())

    def pending_notices(self, tenant_id: str) -> tuple:
        """Undelivered notices of one tenant. For the host and tests only: never behind a tenant-facing route."""
        if not (isinstance(tenant_id, str) and tenant_id):
            raise ValueError("tenant_id is required")
        with self._tx(write=False) as db:
            return tuple(AgentNotice(*row) for row in db.notices(tenant_id))

    def _send_notices(self, now) -> None:
        """On a tick that runs, after each run and at its end. Never dropped: a notice is taken by one worker, and before
        it is sent its next attempt is written down, after a doubling interval (at most NOTICE_MAX_BACKOFF_S); it is
        logged at its first failure and when the interval grows, and once the interval is the longest there is one alert.
        A newer end of a run takes the place of a waiting one of the same kind and goes on counting its failures.
        No tenant holds back another: each has its first notice sent before anybody's second; after one failure all
        notices of that tenant wait at least NOTICE_BASE_S; a tick spends NOTICE_PASS_S on notices, and then the one that is
        under way may go on until its limit: a channel that hangs is given up after NOTIFY_TIMEOUT_S, the record of a notice
        after AUDIT_TIMEOUT_S, and the tick goes on. A pause stays whatever happens here."""
        if self._notifier is None or self._post_left <= 0:
            return                                                # no notifier: logged once, when the notice was queued
        began = time.monotonic()
        try:
            with self._tx(write=False) as db:
                todo = db.due_notices(now)
            for tenant_id, notice_id in todo:
                if tenant_id in self._post_failed:
                    continue
                if time.monotonic() - began >= self._post_left:
                    break
                self._send_notice(tenant_id, notice_id, now)
        except ScheduleRefused:                                   # logged by `_tx`; the notices stay in the store
            return
        finally:
            self._post_left -= time.monotonic() - began

    def _send_notice(self, tenant_id: str, notice_id: str, now) -> None:
        try:
            with self._tx() as db:
                taken = db.take_notice(tenant_id, notice_id, now, _notice_wait)
        except ScheduleRefused as exc:
            if exc.detail != DAMAGED:
                raise
            self._post_failed.add(tenant_id)                      # logged by `_tx`; the others go on
            return
        if taken is None:                                         # another worker has it
            return
        fields, attempts, alerted = taken
        try:
            self._channel.call(tenant_id, self._notifier.notify, AgentNotice(*fields))
        except Exception as exc:
            self._post_failed.add(tenant_id)
            wait = _notice_wait(attempts)
            if attempts == 0 or wait > _notice_wait(attempts - 1):
                log.error("notice %s not delivered (attempt %d, next in %d s): %s", notice_id, attempts + 1, wait,
                          type(exc).__name__)
            told = isinstance(exc, NoTenantAdmins) and exc.owner_told
            rang = wait >= NOTICE_MAX_BACKOFF_S and not alerted and self._alert("notice_stuck", tenant_id, fields[2])
            if told or rang:
                with self._tx() as db:
                    db.mark_notice(tenant_id, notice_id, told, rang)
            return
        with self._tx() as db:
            db.drop_notice(tenant_id, notice_id, fields[4])
        if attempts:
            log.info("notice %s delivered after %d failed attempts", notice_id, attempts)

    def _hold_back(self, now) -> None:
        """At the end of the tick, so also for what was queued after the failure."""
        if self._post_failed:
            try:
                with self._tx() as db:
                    for tenant_id in self._post_failed:
                        db.hold_back(tenant_id, now + NOTICE_BASE_S)
            except ScheduleRefused:                               # logged by `_tx`: they are only asked a little earlier
                return

    def _alert(self, name: str, tenant_id: str | None, schedule_id: str | None) -> bool:
        """False when the host's hook failed. Without a hook the log is the alert."""
        log.error("scheduler alert name=%s tenant=%s schedule=%s", name, tenant_id, schedule_id)
        try:
            if self._on_alert is not None:
                self._on_alert(name, tenant_id, schedule_id)
            return True
        except Exception as exc:
            log.error("scheduler alert hook failed: %s", type(exc).__name__)
            return False

    def _clock_event(self, type_: str, last) -> None:
        try:
            data = {} if last is None else {"last_accepted": datetime.fromtimestamp(last, timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")}                            # registry: last_accepted is a timestamp string
            self._record(type_, "platform", None, data)   # platform events (contract 4 section 3)
        except ScheduleRefused:
            log.error("%s not audited", type_)

    @staticmethod
    def _due(kept: Kept | None, now) -> tuple:
        """(schedule, slot) when a slot is due, else (None, -1)."""
        if kept is None or not kept.sch.active or now < kept.sch.start_at:
            return None, -1
        slot = _slot_at(kept.sch, now)
        if slot <= kept.last_slot or (kept.claimed_at is not None and now - kept.claimed_at < MIN_CADENCE_S):
            return None, -1                                       # real-time floor: start_at edits cannot speed it up
        return kept.sch, slot

    def _claim(self, db, sch: Schedule, times: _TickTime, stop, refusal):
        """In one transaction: re-read the schedule, claim its slot, hold its cap and open its run, or say why not.
        Returns (schedule, slot, refusal, the run's beginning), or None when there is nothing to do. `stop` is the gate's
        answer and `refusal` the one about its owner, both looked up just before for the schedule as `sch` says it. The
        beginning is read here: the tick may have started long ago, and the time a run has and the time after which others
        take it for lost must count from the same moment."""
        cur, slot = self._due(db.get(sch.tenant_id, sch.id), times.start)
        if cur is None or stop is None and cur != sch:            # taken by another worker, or edited: then due next tick
            return None
        sch = cur
        if stop is None and (run := db.open_of(sch)) is not None:
            if (sch.tenant_id, run[0]) in self._mine or type(run[1]) in (int, float) and run[1] >= times.start:
                return sch, slot, "overlap", None
            refusal = refusal or ("platform_unavailable", DAMAGED)       # overdue, and this tick could not take it for lost
        why, began = stop or refusal, None                        # a stopped slot is claimed, so it is dropped (ALP-025)
        if why is None and db.spent(*_owner(sch), times.start) + db.held(*_owner(sch)) + sch.run_cap > sch.period_cap:
            why = "budget_exhausted"
        if why is None:
            began = times.read()
            if began is None:                                     # no time: the slot stays due
                return None
        db.mark(sch, slot, times.start)
        if why is None:
            db.open_run(sch, _run_id(sch, slot), slot, began + MAX_RUN_S + LOST_AFTER_S)
        elif why in ("owner_permission_lost", "budget_exhausted"):
            self._suspend(db, sch, why)                           # paused until the owner resumes (ALP-026, ALP-033, Q-598)
        return sch, slot, why, began

    def _owner_now(self, sch: Schedule) -> tuple:
        """(why the owner's agent may not run now or None, its data-class ceiling)."""
        if any(tenant_id == sch.tenant_id for tenant_id, _ in self._damaged):
            return ("platform_unavailable", DAMAGED), None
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
            self._clock_event("agent.scheduler_clock_fault", self._last_now)
        except BaseException as exc:                              # the audit never blocks settlement
            log.error("settlement clock fault not audited")
            if stop is None and not isinstance(exc, Exception):
                stop = exc                                        # a hard stop is re-raised after settling
        return hi, stop

    def _suspend(self, db, sch: Schedule, reason: str) -> None:
        """With its notice, in the transaction that found the reason. `_tell_suspended` audits it, and a failed audit
        changes nothing about it."""
        db.put(replace(sch, active=False))
        try:
            db.add_notice(notice_for(sch.tenant_id, sch.id, sch.owner_id, reason, sch.version, self._last_now))
        except ValueError:
            log.error("schedule %s suspended without an admin notice", sch.id)

    def _tell_suspended(self, sch: Schedule, reason: str) -> None:
        if self._notifier is None:
            log.error("schedule %s suspended; no notifier, so its admin notice stays pending", sch.id)
        self._audit("agent.schedule_suspended", sch, None, _later=True, reason=reason)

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

    def _run(self, sch: Schedule, times: _TickTime, agent, begun: dict):
        now, sid = times.start, sch.id
        with self._tx(write=False) as db:                         # as it is now: runs before this one took their time
            sch, _ = self._due(db.get(sch.tenant_id, sid), now)
        if sch is None:
            return None
        gate = RunGate(self._kill, sch.tenant_id, gateway_agent_id(sid), silent=self.silent)
        stop = gate.check(now)
        refusal, ceiling = self._owner_now(sch) if stop is None else (None, None)
        try:
            with self._tx() as db:
                claimed = self._claim(db, sch, times, stop, refusal)
        except ScheduleRefused as exc:
            if exc.detail != DAMAGED:
                raise
            with self._tx() as db:                                # an amount of this owner: the slot is refused, and audited
                claimed = self._claim(db, sch, times, stop, (exc.code, DAMAGED))
        if claimed is None:
            return None
        sch, slot, why, began = claimed
        if why is None or why == "budget_exhausted":              # then the amounts of the owner were read
            self._unread.discard(_owner(sch))
        run_id = _run_id(sch, slot)
        if why is not None:
            why, extra = why if isinstance(why, tuple) else (why, {})
            extra = {"detail": extra} if extra else {}
            if why in ("owner_permission_lost", "budget_exhausted"):
                try:
                    self._tell_suspended(sch, why)
                except ScheduleRefused:                                              # the refusal has its own record
                    log.error("schedule %s was suspended and that was not audited", sid)
            kind = "agent.budget_exceeded" if why == "budget_exhausted" else "agent.run_refused"
            if why == "budget_exhausted":
                extra["budget_kind"] = "period"                                      # registry field name
            damaged = extra.get("detail") == DAMAGED
            if stop is None and not damaged:                                         # else it is not about a budget
                extra["scope"] = "period"
                try:
                    with self._tx(write=False) as db:
                        extra["spent"] = db.spent(*_owner(sch), now)
                except ScheduleRefused as exc:                                       # the refusal is told without it
                    damaged = exc.detail == DAMAGED
            if damaged:
                self._tell_unread(sch)
            self._audit(kind, sch, None, _later=True, run_id=run_id, slot=slot, code=why, **extra)
            return RunRecord(run_id, sid, slot, "refused", why, extra.get("detail", ""), tenant_id=sch.tenant_id)
        self._mine[(sch.tenant_id, run_id)] = sid
        meter, owed, drafts, cost, desk, rec, stopped = None, None, [], 0, None, None, False
        registered = False                                        # with identity, or it may be
        kinds = self._own_drafts or frozenset(sch.tools)
        try:
            self._check_tools(sch)
            principal = {"service": "operate", "tenant_id": sch.tenant_id, "actor_kind": "agent",
                         "actor_id": gateway_agent_id(sid), "role_ids": [sch.agent_role], "on_behalf_of": sch.owner_id,
                         "agent_id": gateway_agent_id(sid), "run_id": run_id,
                         **({"thread_id": run_id} if self._runs is None else {}),    # no chat, no thread (Q-937)
                         "tool_grant": list(sch.tools), "grant_max_data_class": ceiling}
            try:
                check_market(self._market_for(sch.tenant_id))     # OPR-026: before any model port exists
            except MarketRefused as exc:
                raise ScheduleRefused(exc.reason) from None
            except Exception as exc:
                raise ScheduleRefused("market_unknown") from exc
            start = times.read()
            if start is None:
                raise ScheduleRefused("clock_fault")
            _refuse_if_stopped(gate, start)                       # switched off since the claim: no port is made
            if self._runs is not None:
                registered = True                                 # first: a call that is given up may still be written
                try:
                    self._runs.start(sch, gateway_agent_id(sid), run_id, slot)
                except Exception as exc:
                    raise ScheduleRefused("platform_unavailable", "run_not_registered") from exc
            try:
                port = self._factory(copy.deepcopy(principal), {"run": sch.run_cap})
            except Exception as exc:
                raise ScheduleRefused("platform_unavailable") from exc
            if getattr(port, "principal", {}).get("tenant_id") != sch.tenant_id:
                raise ScheduleRefused("tenant_mismatch")
            if "tenant" not in tuple(getattr(port, "layers", ())) or "run" not in tuple(getattr(port, "layers", ())):
                raise ScheduleRefused("tenant_budget_missing")
            with self._tx(write=False) as db:
                owed = db.owed(sch)
            meter = _Meter(port, sch, run_id, times, began, gate, owed)
            begun[run_id] = sch, meter, gate
            desk = self._open_reads(principal)
            meter.check_step()                                    # switched off meanwhile: the run never starts
            self._audit("agent.run_started", sch, None, meter, run_id=run_id, slot=slot)
            caller = {k: principal[k] for k in ("tenant_id", "actor_kind", "actor_id", "role_ids", "on_behalf_of",
                                                "agent_id", "run_id", "thread_id") if k in principal} | {
                                                    "correlation_id": run_id}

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
            with self._tx(write=False) as db:                     # after the lookup, which may have waited
                changed = self._changed(db, sch)
            if changed:
                raise ScheduleRefused("schedule_changed")
            if any(not isinstance(d, dict) or d.get("tool") not in kinds for d in drafts):
                raise ScheduleRefused("tool_not_allowed")
            final = tuple({"tool": d["tool"], "args": d.get("args"), "tainted": True} for d in drafts)
            cost = meter.settled()
            if registered:                                        # saved before the run is reported finished
                try:
                    self._runs.end(sch.tenant_id, run_id, "completed")
                except Exception as exc:
                    raise ScheduleRefused("platform_unavailable", "run_not_ended") from exc
            for d in final:
                self._audit("agent.tool_proposed", sch, None, meter, run_id=run_id, slot=slot, tool=d["tool"], tainted=True)
            self._audit("agent.run_completed", sch, None, meter, run_id=run_id, slot=slot, cost=cost, drafts=len(final),
                        overrun=cost > sch.run_cap, tainted=True)
            rec = RunRecord(run_id, sid, slot, "completed", cost=cost, drafts=final, tenant_id=sch.tenant_id)
        except BaseException as exc:                              # fail closed: drafts discarded, spend settled
            interrupted = "interrupted" if isinstance(exc, HARD_STOP) else ""    # for the host to count (ADR item 7)
            code, detail = (exc.code, exc.detail) if isinstance(exc, ScheduleRefused) else ("run_failed", interrupted)
            cut_off, stopped = None, bool(interrupted)            # the stop signal that ended the look below
            if meter is not None and gate.stop is None and not isinstance(exc, HARD_STOP):
                try:
                    gate.check(now)                               # stopped since the last step that asked (ALP-025)
                except BaseException as signalled:                # a stop signal meanwhile: record the end first
                    cut_off, stopped = signalled, True
            if gate.stop is not None:                             # whatever the agent raised after it was stopped
                code, detail = gate.stop
            elif meter is not None and meter.over is not None:    # the same for a wrong time
                code, detail = meter.over, interrupted
            elif meter is not None and meter.blind and code in SELF_CAUSED | {"port_refused", "platform_unavailable"}:
                code, detail = NO_COST
            cost = meter.settled() if meter is not None else 0
            if registered:                                        # the same for a failure, a kill and a revoke
                try:
                    self._runs.end(sch.tenant_id, run_id, RUN_ENDS.get(code, "failed"))
                except Exception as failed:                       # it gets no token after RUN_MAX_AGE, and the sweep ends it
                    log.error("run %s: its end was not registered: %s", run_id, type(failed).__name__)
                    detail = detail or "run_not_ended"            # so the record does not say more than is true
                except BaseException as signalled:                # a stop signal: record the end first
                    cut_off, stopped = signalled, True
            try:
                self._audit("agent.run_failed", sch, None, meter, _later=True, run_id=run_id, slot=slot, code=code,
                            detail=detail, cost=cost)
            except ScheduleRefused:
                log.error("run %s failed and its failure was not audited", run_id)
                code, detail = "audit_unavailable", code
            # outages, timeouts, refusals and stop signals never count
            if code in SELF_CAUSED and cut_off is None and not isinstance(exc, HARD_STOP):
                self._count_failure(sch)
            if cut_off is not None:
                raise cut_off
            if isinstance(exc, HARD_STOP):
                raise
            rec = RunRecord(run_id, sid, slot, "failed", code, detail, cost, tenant_id=sch.tenant_id)
        finally:
            if meter is not None and cost == 0:
                cost = meter.settled()
            at, stop = self._settled_at(times, meter)
            missed = self._settle(sch, run_id, at, max(0, cost), good=rec is not None and rec.outcome == "completed",
                                  interrupted=stopped or stop is not None, owed=(owed, meter.owed) if meter else (None, None))
            if desk is not None:
                try:
                    desk.close()
                except Exception as exc:                          # the run stands; the port keeps what it reserved
                    log.error("run %s: its reads were not closed: %s", run_id, type(exc).__name__)
            if stop is not None:
                raise stop
        if missed and rec.outcome == "completed":
            return self._withhold(rec, sch, meter, missed)
        return rec

    def _settle(self, sch: Schedule, run_id: str, at, cost: int, good: bool, interrupted: bool, owed: tuple) -> str | None:
        """The run's hold becomes its cost, once. When that cannot be written the hold stays and is booked as spent later,
        like that of a run whose worker is gone; the run then hands over nothing. Returns why, or None."""
        try:
            with self._tx() as db:
                ours = db.settle(*_owner(sch), run_id, at, cost)
                if ours and self._notifier is not None:           # if this worker stops before `_end`, this is told
                    db.add_notice(self._end_notice(sch, run_id, "run_failed"), at + MAX_RUN_S + LOST_AFTER_S)
                if good and ours:
                    db.set_fails(sch, 0)
                if owed[1] != owed[0]:                            # (before, now): the run whose cost never appeared
                    db.set_owed(sch, owed[1])
                in_a_row = db.count_interrupted(sch, interrupted) if ours else 0
            self._alert_interrupted(sch, in_a_row)
            if owed[1] not in (None, owed[0]):
                self._alert(NO_COST[1], sch.tenant_id, sch.id)
            return None if ours else "run_timeout"                # given up as lost: its time was over long ago
        except ScheduleRefused as exc:
            log.error("run %s was not settled: its whole hold counts", run_id)
            return exc.code
        finally:
            self._mine.pop((sch.tenant_id, run_id), None)

    def _alert_interrupted(self, sch: Schedule, in_a_row: int) -> None:
        """Not the agent's failure as far as anybody can tell from here, but the same agent every time is no accident."""
        if in_a_row >= MAX_INTERRUPTED:
            self._alert("runs_interrupted", sch.tenant_id, sch.id)

    def _count_failure(self, sch: Schedule) -> None:
        try:
            with self._tx() as db:
                kept = db.get(sch.tenant_id, sch.id)
                db.set_fails(sch, kept.fails + 1)
                if off := kept.fails + 1 >= MAX_FAILURES and kept.sch.active:
                    self._suspend(db, kept.sch, "repeated_failures")
            if off:
                self._tell_suspended(kept.sch, "repeated_failures")
        except ScheduleRefused as exc:                            # not counted, or suspended without an audit record
            log.error("schedule %s: its failure was not fully recorded: %s", sch.id, exc.code)
