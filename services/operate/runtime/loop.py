"""The agent loop: a deterministic turn state machine around an injected model.

    plan (build request) -> call model -> parse tool calls -> classify (allow-list, risk) -> execute through the
    Tool API port only -> observe (result becomes L3 data) -> repeat, until an answer, an interrupt, a cap or a cancel.

All variation comes from the model port; ids and time come from injected helpers, so one script gives one trace.
Any exception inside a run (port or not) goes through the error firewall and ends with a run span (fail closed)."""
from __future__ import annotations

import dataclasses
import logging
from typing import Iterator, Optional

from reports.errors import ReportError

from .allowlist import Allowlist
from .errors import both_languages, firewall_exception, map_tool_error
from .models import (Caller, Limits, ModelReply, ModelRequest, RunEvent, RunResult, Span, Step, TaintState, ToolCall,
                     ToolRequest, ToolResponse, Usage)
from .ports import CHARGE_UNCONFIRMED, BudgetStop, CancelToken, Clock, EventSink, Ids, ModelPort, ToolPort, TraceStore
from privacy.fields import filter_result
from privacy.market import MarketRefused
from privacy.mask import mask_value

from .untrusted import args_hash, canonical, redact_args, sha, wrap_data

log = logging.getLogger("agent_runtime")
MAX_CALLS_PER_REPLY = 8
MAX_DATA_ITEMS = 16
_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "R4": 4}


class _Stop(Exception):
    def __init__(self, status, reason, code=None, kind=None):
        super().__init__(reason)
        self.status, self.reason, self.code, self.kind = status, reason, code, kind


def _nonneg(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def check_reply(reply) -> ModelReply:
    """Boundary check on what a model port returns (M4). Raises TypeError or ValueError; the loop fails closed."""
    if not isinstance(reply, ModelReply) or not isinstance(reply.text, str):
        raise TypeError("model port returned no ModelReply")
    if not isinstance(reply.tool_calls, (tuple, list)) or not isinstance(reply.usage, Usage):
        raise TypeError("model reply has malformed calls or usage")
    u = reply.usage
    if not all(_nonneg(v) for v in (u.input_tokens, u.output_tokens, u.cached_tokens, u.cost_micro_usd)):
        raise ValueError("model usage must be non-negative integers")
    return reply


def _same_question(later: dict, earlier: dict) -> bool:
    """The same arguments again, or with the month or the day that was left out. Every other new argument narrows the
    figure (a branch, a customer), so the wider one that was refused was still not given."""
    return later == {**{k: later[k] for k in ("period", "as_of") if k in later}, **earlier}


def idempotency_key(run_id: str, step: int, tool: str, args: dict) -> str:
    """Same (run, step, tool, canonical args) gives the same key, so a replayed step is de-duplicated (M2)."""
    return "idem_" + sha(canonical([run_id, step, tool, args]))[7:39]


class AgentLoop:
    def __init__(self, *, model: ModelPort, tools: ToolPort, allow: Allowlist, limits: Limits, clock: Clock, ids: Ids,
                 traces: TraceStore, events: Optional[EventSink] = None, cancel: Optional[CancelToken] = None,
                 emit_run_events: bool = True, hash_salt: Optional[bytes] = None):
        self.model, self.tools, self.allow, self.lim = model, tools, allow, limits
        self.clock, self.ids, self.traces, self.events = clock, ids, traces, events
        self.cancel = cancel or CancelToken()
        self.emit_run_events = emit_run_events
        self.hash_salt = hash_salt  # per-tenant key for args hashes; None: no hash is written

    # ---- helpers -------------------------------------------------------------------------------------------
    def _tool_end(self, cid: str, name: str, args: dict, status: str, said=None, **data) -> RunEvent:
        """`replaces`: the earlier refused tries this one settles, so the person reads one line per answer. Only a try of
        the same tool with the same question (`_same_question`): a new or a dropped branch or another month settles
        nothing, nor does an error without a reason, and a figure that was given is never settled away."""
        settled = [c for c, n, a in self._refused if (said or status != "error") and n == name and _same_question(args, a)]
        self._refused = [r for r in self._refused if r[0] not in settled]
        if said and status == "error":
            self._refused.append((cid, name, args))
        return RunEvent("tool_end", {"call_id": cid, "status": status, **data, **({"said": said} if said else {}),
                                     **({"replaces": settled} if settled else {})})

    def _ms(self) -> int:
        return int(round((self.clock() - self._t0) * 1000))

    def _event(self, type_: str, data: dict) -> None:
        if self.events is None or (type_ in ("agent.run_started", "agent.run_completed", "agent.run_failed")
                                   and not self.emit_run_events):
            return
        trace = {"model_id": str(getattr(self.model, "model_id", "unknown"))[:256],
                 "prompt_version": str(getattr(self.model, "prompt_version", "unversioned"))[:256],
                 **({"audit_id": self.correlation_id} if self.correlation_id else {})}
        try:
            self.events.emit(self.c.tenant_id, self.c.user_id, type_, {"run_id": self.audit_run_id, **data}, trace)
        except Exception:
            log.exception("runtime event sink failed")

    def _span(self, kind, started, outcome, **kw) -> Span:
        sp = Span(span_id=self.ids.new_id("span"), run_id=self.run_id, tenant_id=self.c.tenant_id, step=self.steps,
                  kind=kind, started_ms=started, ended_ms=self._ms(), outcome=outcome,
                  correlation_id=self.correlation_id, **kw)
        try:
            self.traces.append(sp)
        except Exception:
            log.exception("trace store append failed")
        return sp

    def _check_caps(self, projecting: bool) -> None:
        lim = self.lim
        if self.cancel.cancelled:
            raise _Stop("cancelled", "cancelled", "cancelled")
        if self.clock() - self._t0 >= lim.max_wall_s:
            raise _Stop("stopped", "wall_clock", "budget_exceeded", "wall_clock")
        if projecting:
            if self.steps >= lim.max_steps:
                raise _Stop("stopped", "max_steps", "budget_exceeded", "steps")
            if self.tokens + lim.est_input_tokens + lim.est_output_tokens > lim.max_total_tokens:
                raise _Stop("stopped", "max_tokens", "budget_exceeded", "tokens")
        elif self.tokens > lim.max_total_tokens:
            raise _Stop("stopped", "max_tokens", "budget_exceeded", "tokens")
        cap = lim.max_cost_micro_usd
        nxt = max(lim.est_call_cost_micro_usd, self.max_step_cost)  # project the next call (M6)
        if self.cost > cap or (projecting and (self.cost >= cap or self.cost + nxt > cap)):
            raise _Stop("stopped", "max_cost", "budget_exceeded", "cost")

    def _taint(self, source: str) -> None:
        self.tainted, self.taint = True, self.taint.add(source)

    # ---- run -----------------------------------------------------------------------------------------------
    def run(self, **kw) -> RunResult:
        result = None
        for ev in self.stream(**kw):
            if ev.kind == "done":
                result = ev.result
        return result

    def stream(self, *, caller: Caller, run_id: str, user_text: str, instructions: str = "",
               locale: str = "en", taint: Optional[TaintState] = None,
               correlation_id: Optional[str] = None, audit_run_id: str = "") -> Iterator[RunEvent]:
        """`taint` is the session's taint carried in from earlier turns (OPR-010 persists `RunResult.taint_state`).
        `correlation_id` is the server's audit id of the run: on every span, and `trace.audit_id` of every event.
        `audit_run_id` is `data.run_id` of every event when a client chose `run_id`; else the events carry `run_id`."""
        self.c, self.run_id, self.correlation_id, self._t0 = caller, run_id, correlation_id, self.clock()
        self.audit_run_id = audit_run_id or run_id
        self.steps = self.dispatched = self.tokens = self.cost = self.refusals = self.needs_count = 0
        self.max_step_cost = 0
        self.taint = taint if isinstance(taint, TaintState) else TaintState()
        self.tainted = bool(self.taint.tainted)
        self.usage_in, self.usage_out, self.usage_cached = 0, 0, 0
        self.approvals, self.needs = [], []
        self._refused = []  # (call id, tool, arguments) of refusals the person is told about and no later try settled
        history, data, seen = [], [], {}
        answer, run_started = "", self._ms()
        self._event("agent.run_started", {})
        try:
            if not caller.tenant_id or not caller.user_id or not caller.role_ids:
                raise _Stop("failed", "error", "permission_denied")  # no roles: fail closed
            bound = getattr(self.model, "tenant_id", None)
            roles = frozenset(r for r in caller.role_ids if isinstance(r, str) and r)
            if (bound is not None and bound != caller.tenant_id) or frozenset(self.allow.role_ids) != roles:
                raise _Stop("failed", "error", "internal_error")  # wiring fault: another tenant's port or roles
            cap = self.allow.max_tool_calls
            limit_calls = self.lim.max_tool_calls if cap is None else min(self.lim.max_tool_calls, max(0, int(cap)))
            while True:
                self._check_caps(True)
                req = ModelRequest(instructions=instructions, user_turn=user_text, steps=tuple(history),
                                   data=tuple(data), tools=self.allow.specs(), tainted=self.tainted, locale=locale)
                m0 = self._ms()
                try:
                    reply = check_reply(self.model.complete(req))
                except BudgetStop as e:
                    if e.kind == CHARGE_UNCONFIRMED:  # not a used-up budget: no `agent.budget_exceeded` (OPR-045)
                        self._span("model", m0, "charge_unconfirmed", error_code="ai_charge_unconfirmed")
                        raise _Stop("stopped", "charge_unconfirmed", "ai_charge_unconfirmed")
                    self._span("model", m0, "budget_stop", error_code="budget_exceeded")
                    raise _Stop("stopped", "budget", "budget_exceeded", str(getattr(e, "kind", "") or "cost")[:64])
                except MarketRefused as e:  # OPR-026: no model call on this tenant's market; a policy stop, not a fault
                    self._span("model", m0, "market_refused", error_code="ai_unavailable_market")
                    log.info("model call refused for the tenant's market (%s), run %s", e.reason, self.run_id)
                    raise _Stop("stopped", "market", "ai_unavailable_market")
                except Exception as e:
                    err = firewall_exception(e)
                    self._span("model", m0, "error", error_code=err["code"])
                    raise _Stop("failed", "error", "internal_error")
                self.steps += 1
                u = reply.usage
                self.tokens += u.input_tokens + u.output_tokens
                self.cost += u.cost_micro_usd
                self.max_step_cost = max(self.max_step_cost, u.cost_micro_usd)
                self.usage_in, self.usage_out, self.usage_cached = (self.usage_in + u.input_tokens,
                                                                    self.usage_out + u.output_tokens,
                                                                    self.usage_cached + u.cached_tokens)
                self._span("model", m0, "ok", input_tokens=u.input_tokens, output_tokens=u.output_tokens,
                           cached_tokens=u.cached_tokens, cost_micro_usd=u.cost_micro_usd, tainted=self.tainted)
                yield RunEvent("usage", {"usage": u})
                if reply.text:
                    yield RunEvent("text", {"text": reply.text})
                calls = tuple(c for c in reply.tool_calls if isinstance(c, ToolCall))
                if not calls:
                    answer = reply.text
                    break
                self._check_caps(False)  # over a token or cost cap: do not act on this reply
                observed, interrupted = [], False
                for i, call in enumerate(calls):
                    if interrupted or i >= MAX_CALLS_PER_REPLY:
                        self._span("tool", self._ms(), "skipped", tool=self._known(call.name))
                        continue
                    if self.cancel.cancelled:
                        raise _Stop("cancelled", "cancelled", "cancelled")
                    self._check_caps(False)
                    obs, item, pend = yield from self._one(call, limit_calls, seen)
                    observed.append((call, obs))
                    if item:
                        data.append(item)
                        del data[:-MAX_DATA_ITEMS]
                    if pend:
                        self.approvals.append(pend)
                        interrupted = True
                    if self._stop is not None:
                        raise self._stop
                    if self.refusals >= self.lim.max_refusals:
                        raise _Stop("stopped", "refusals", "budget_exceeded", "refusals")
                    if self.needs_count >= self.lim.max_refusals:  # a policy outcome, not an auth failure (M3)
                        raise _Stop("stopped", "needs_approval", "needs_approval")
                history.append(Step(reply.text, tuple(observed)))
                if interrupted:
                    raise _Stop("interrupted", "interrupt")
            result = self._finish("completed", "none", answer, None, run_started)
        except _Stop as s:
            result = self._finish(s.status, s.reason, answer, s.code, run_started, s.kind)
        except GeneratorExit:
            raise
        except Exception as e:  # anything else: firewall, trace, fail closed (M4)
            err = firewall_exception(e)
            result = self._finish("failed", "error", answer, "internal_error", run_started, corr=err["correlation_id"])
        yield RunEvent("done", {}, result)

    def _finish(self, status, reason, answer, code, started, kind=None, corr=None) -> RunResult:
        if kind:
            self._event("agent.budget_exceeded", {"budget_kind": kind})
        usage = Usage(self.usage_in, self.usage_out, self.usage_cached, self.cost)
        res = RunResult(status=status, stop_reason=reason, answer=answer, error_code=code,
                        approval_ids=tuple(self.approvals), needs_approval=tuple(dict.fromkeys(self.needs)),
                        steps=self.steps, tool_calls=self.dispatched, tainted=self.tainted, usage=usage,
                        taint_state=self.taint)
        self._span("run", started, status if status != "stopped" else f"stopped:{reason}", error_code=code,
                   input_tokens=self.usage_in, output_tokens=self.usage_out, cached_tokens=self.usage_cached,
                   cost_micro_usd=self.cost, tainted=self.tainted,
                   approval_id=self.approvals[0] if self.approvals else None,
                   flags=(f"correlation_id:{corr}",) if corr else ())
        if status in ("completed", "interrupted"):
            self._event("agent.run_completed", {})
        else:
            self._event("agent.run_failed", {"error_code": code or "internal_error"})
        return res

    # ---- one tool call -------------------------------------------------------------------------------------
    _stop = None

    def _known(self, name) -> str:
        """Audit and trace never carry a model-written name: only a tool of this tenant's set, else `unknown`."""
        return name if isinstance(name, str) and name in self.allow.defs else "unknown"

    def _one(self, call: ToolCall, limit_calls: int, seen: dict):
        """Returns (observation text, DataItem or None, approval id or None). Yields tool events."""
        self._stop, t0 = None, self._ms()
        name = str(call.name)[:96]
        label = self._known(call.name)
        args = call.arguments if isinstance(call.arguments, dict) else None
        ok_size = args is not None and len(canonical(args).encode()) <= self.lim.max_args_bytes
        red = redact_args(args) if ok_size else None
        ahash = args_hash(canonical(args), self.hash_salt) if ok_size else None
        dec = self.allow.classify(name, args if ok_size else {}, self.tainted)
        self._event("agent.tool_proposed", {"tool": label, "tainted": self.tainted})
        base = dict(tool=label, risk_class=dec.risk, args_redacted=red, args_hash=ahash, tainted=self.tainted)
        if not ok_size:
            self.refusals += 1
            self._span("tool", t0, "refused", error_code="invalid_arguments", **base)
            return "error: invalid_arguments", None, None
        if dec.kind == "refused":
            self.refusals += 1
            self._span("tool", t0, f"refused:{dec.reason}",
                       error_code="invalid_arguments" if dec.reason == "invalid_arguments" else "permission_denied",
                       **base)
            return f"refused: {dec.reason}", None, None
        if dec.kind == "needs_approval":
            self.needs_count += 1
            self.needs.append(label)
            self._span("tool", t0, "needs_approval", **base)
            return "not performed: this action needs human approval", None, None
        propose = dec.kind == "propose"
        if propose and getattr(self.tools, "supports_propose", False) is not True:
            # H3: never hand an R2 or tainted R1 call to a port that cannot park it; nothing is dispatched
            self._span("tool", t0, "propose_unavailable", error_code="propose_unavailable", **base)
            self._stop = _Stop("stopped", "propose_unavailable", "propose_unavailable")
            return "not performed: confirmation is not available", None, None
        fp = (name, canonical(args))
        seen[fp] = seen.get(fp, 0) + 1
        allowed = self.lim.max_repeat_calls if _RANK.get(dec.risk, 9) == 0 else 1  # an identical write runs once
        if seen[fp] > allowed:
            self.refusals += 1
            self._span("tool", t0, "repeat_blocked", **base)
            if self.refusals >= self.lim.max_refusals:
                self._stop = _Stop("stopped", "loop_guard", "budget_exceeded", "loop_guard")
            return "blocked: identical call repeated", None, None
        if self.dispatched >= limit_calls:
            self._span("tool", t0, "cap_tool_calls", **base)
            self._stop = _Stop("stopped", "max_tool_calls", "budget_exceeded", "tool_calls")
            return "not performed: tool call limit reached", None, None
        self.dispatched += 1
        req = ToolRequest(tool=name, arguments=dict(args),
                          idempotency_key=idempotency_key(self.run_id, self.steps, name, args),
                          tenant_id=self.c.tenant_id, user_id=self.c.user_id, role_ids=tuple(self.c.role_ids),
                          session_id=self.c.session_id, run_id=self.run_id, agent_class=True, tainted=self.tainted,
                          propose=propose)
        cid = self.ids.new_id("call")
        yield RunEvent("tool_start", {"call_id": cid, "tool": name, "args": red})
        try:
            resp = self.tools.call(req)
            status = resp.status
        except ReportError as e:  # a coded refusal: class and retry come from the catalog, not the firewall
            resp, status = ToolResponse(status="error", error={"code": e.code}, said=e.said), "error"
        except Exception as e:
            err = firewall_exception(e)
            self._span("tool", t0, "error", error_code=err["code"], **base)
            yield RunEvent("tool_end", {"call_id": cid, "status": "error", "code": err["code"]})
            return f"error: {err['code']}", None, None
        audit = resp.audit_id if isinstance(resp.audit_id, str) else None
        if status == "pending_approval":
            aid = (resp.approval or {}).get("id") if isinstance(resp.approval, dict) else None
            if not isinstance(aid, str) or not aid:
                self._span("tool", t0, "error", error_code="internal_error", audit_id=audit, **base)
                self._stop = _Stop("failed", "error", "internal_error")
                return "error: internal_error", None, None
            self._span("tool", t0, "pending_approval", approval_id=aid, audit_id=audit, **base)
            yield RunEvent("approval", {"approval_id": aid, "tool": name})
            yield self._tool_end(cid, name, args, "pending_approval", approval_id=aid)
            return "pending human approval; the run stops here", None, aid
        if status == "ok":
            if propose:  # tripwire only: the pre-flight above and the Tool API itself are the controls (Q-232)
                self._span("tool", t0, "unexpected_execution", error_code="internal_error", audit_id=audit, **base)
                self._stop = _Stop("failed", "error", "internal_error")
                yield RunEvent("tool_end", {"call_id": cid, "status": "error", "code": "internal_error"})
                return "error: internal_error", None, None
            shown = filter_result(self.allow.defs.get(name), self.c.role_ids, resp.result, self.allow.defs.values())  # OPR-026
            shown = mask_value(shown)  # string leaves only, before truncation cuts an id; keys and numbers kept
            shown = shown if isinstance(shown, str) else canonical(shown)
            item = wrap_data(self.ids.new_id("data"), f"tool:{name}", shown, self.lim.max_result_chars)
            item = dataclasses.replace(item, flags=tuple(item.flags) + ("pd", "pd_masked"))  # the gate skips it
            self._taint(f"tool:{name}")  # every tool result is L3 until a deterministic-class rule exists (Q-231)
            if "instruction_like" in item.flags:
                self._event("agent.output_flagged", {"reason_code": "instruction_like"})
            self._span("tool", t0, "ok", flags=item.flags, audit_id=audit, **{**base, "tainted": True})
            yield self._tool_end(cid, name, args, "ok", resp.said if both_languages(resp.said) else None)
            return f"ok: result in data item {item.content_id}", item, None
        err = map_tool_error(resp.error)
        self._span("tool", t0, "error", error_code=err["code"], audit_id=audit, **base)
        told = {"message_key": err["message_key"]} if "domain" in err else {}  # report refusals name their text
        # The person reads the reason itself (of the report code where it holds names, which are for the person only), and the
        # model gets the catalog's sentence, so it need not guess one.
        said = resp.said if {"said", "domain"} <= set(err) and both_languages(resp.said) else err.get("said")
        yield self._tool_end(cid, name, args, "error", said, code=err["code"], **told)
        if err["code"] == "budget_exceeded":
            self._stop = _Stop("stopped", "budget", "budget_exceeded", "tool_api")
        elif err["code"] == "rate_limited":  # retrying inside this run only spends model steps (SEC-009)
            self._stop = _Stop("stopped", "rate_limited", "budget_exceeded", "rate_limited")
        elif err["code"] == "permission_denied":
            self.refusals += 1
        extra = ""
        if err.get("params"):
            self._taint(f"error:{name}")  # domain params carry engine record values: L3
            extra = f" {canonical(err['params'])}"
        elif "said" in err:  # fixed text of our catalog
            extra = f" {err['said']['en']}"
        return f"error: {err['code']} retryable={str(err['retryable']).lower()}{extra}", None, None
