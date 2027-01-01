"""Tool API call service (OPR-021, Q-613, Q-557): the checks every tool call passes before and after the engine.

Order, all fail closed: authenticate the caller (identity from the request the runtime built from the verified
principal, never from arguments) -> known tool -> arguments shape and 2-decimal quantities -> a workflow tool is narrowed
to the one move it names (transition_call.py; later steps see only that move) -> authorizer port (roles, scope and
fields, `authorize.py`, OPR-004; anything but `Allowed` denies) -> agent eligibility -> agent and tainted approval refusal
-> audit start -> durable deduplication -> a replay is authorised again before it is disclosed -> a write is authorised
again, the engine port runs as the calling user, a read is authorised again before it is shown -> the outcome is stored
and audited. Every call writes an audit record without raw arguments (hash only). No route is registered by this module;
the engine, authorizer, audit sink and store are injected, so nothing here reaches a network.
The engine port gets the caller's tenant and user, never a service identity. An engine failure is stored as the
outcome and never re-sent (ADR-0069 4.2).

Engine port duties (`engine_port.py` holds the last two, over a record store that is not built; no route may run before all
hold):
- Reads: the tool the port gets holds only the caller's roles; the port applies their `requires.scopes_by_role` to every
  read. Rows outside it refuse the whole answer here.
- Lists of the platform (`approval.list_mine`): their rows name no record and no scope that could be checked here. The port
  chooses them by the tool's `requires.roles`, not by the person alone; for an agent that is its one role.
- Writes: every write to a stored record checks, atomically with the write, that the record is still inside the caller's
  scope, at the call's `expected_version` and in a state in which the plan allows this. A record can leave the scope between
  the last check here and the write.
- Moves: a move also needs the record to be in the move's `from` state (the narrowed `transitions[0]["from"]`), in the
  same atomic check. Without it a low-risk move (`cancel_draft`) could act on a record in a later state.
A check that fails writes nothing and raises `EngineRefused`: `not_found` for a record that is gone or outside the scope,
`conflict` when the record, a record named in a field or the plan is no longer what the caller saw, `guard_failed` for a
state in which this cannot be done. The refusal is stored and final for its key: whoever looks again sends a new key.

Taint on a move (Q-919, interim): judged on the riskier of the move and its tool, as contract section 4.1 names tools."""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import re
import time
from decimal import Decimal
import uuid
from dataclasses import dataclass, field

from .authorize import Allowed, Denied
from .dedup import DedupError, DedupStore
from .quantity import quantity_violations
from .result import canonical
from .transition_call import narrow_transition

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_KEY = re.compile(r"(?:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9A-HJKMNP-TV-Z]{26})")
_EFFECTS = ("ledger", "tax", "external_send")
_RETRYABLE = {"invalid_arguments": True, "audit_unavailable": True, "engine_error": False, "conflict": True}
_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "R4": 4}
_TOLD = {"file_unproven": "file"}  # the one reason of a denial that the caller hears: it says what to leave out


class EngineRefused(Exception):
    """An engine port raises this only when it can prove that nothing was written; every other failure on a write is
    unknown. `code` reaches the caller; `reason` is one closed word for the audit record, never a text of the engine."""
    REASONS = frozenset({"refused", "unreadable", "not_built", "record", "linked_record", "version", "changed", "state",
                         "plan"})

    def __init__(self, reason: str = "refused", code: str = "engine_error"):
        super().__init__(reason)
        self.reason = reason if reason in self.REASONS else "refused"
        self.code = code if code in ("engine_error", "not_found", "conflict", "guard_failed") else "engine_error"


@dataclass(frozen=True)
class CallRequest:
    tool: str
    arguments: object
    idempotency_key: str | None
    tenant_id: str | None
    user_id: str | None
    role_ids: tuple = ()
    session_id: str = ""
    agent_class: bool = True
    tainted: bool = True
    claims: object = field(default=None, repr=False)  # the sealed token claims identity decoded for this call
    agent_id: str = ""  # from the server-side run context, never from the request body


def _err(code: str, **details) -> dict:
    return {"status": "error", "error": {"code": code, "message_key": f"errors.{code}",
                                         "retryable": _RETRYABLE.get(code, False), "details": details}}


def _denied(d: Denied) -> dict:
    return _err(d.code, **({"fields": list(d.fields)} if d.fields else {}),
                **({"reason": _TOLD[d.reason]} if d.reason in _TOLD else {}))


def _schema_fields(tool: dict, args: dict) -> list[str]:
    """Pointers of arguments that fail the tool's whole input schema (objects, arrays and money included).
    No schema, no validator or a broken schema all refuse: arguments are never passed on unchecked."""
    sch = tool.get("input_schema")
    try:
        from jsonschema import Draft202012Validator
        if not isinstance(sch, dict):
            return [""]
        Draft202012Validator.check_schema(sch)
        errs = list(Draft202012Validator(sch).iter_errors(args))
    except Exception:
        return [""]
    return sorted({"/" + "/".join(str(x) for x in e.absolute_path) if e.absolute_path else "" for e in errs})


def _cap(v, n=200):
    return v if not isinstance(v, str) or len(v) <= n else v[:n] + "..."


def _ids(ids) -> list:
    return [_cap(x, 64) for x in tuple(ids or ())[:50]]


def _unknown() -> dict:
    """The effect may have happened: ADR-0069 4.2 `upstream_timeout_unknown` (a reason, not a catalog code: the error
    catalog has no such id). Class engine_error, never retryable, a new key is a new action."""
    return _err("engine_error", reason="upstream_timeout_unknown", outcome="unknown")


def _audit_down(tool, resp) -> dict:
    """The terminal audit record failed. When the engine ran (a write that is done or of unknown outcome) a new key would
    post twice: not retryable, the stored outcome answers the same key. A failure before the engine ran stays retryable."""
    e = _err("audit_unavailable")
    ran = tool is not None and not _is_read(tool) and (
        resp.get("status") == "ok" or ((resp.get("error") or {}).get("details") or {}).get("outcome") == "unknown")
    if ran:
        e["error"]["retryable"] = False
    return e


def _field(v):
    return _cap(v) if isinstance(v, str) else (v if v is None or isinstance(v, (bool, int, float)) else type(v).__name__)


def _jsonable(v):
    """Decimal and float to string (numbers come from code, never floats), keys to text; anything else is checked."""
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, float):
        return str(Decimal(repr(v))) if v == v and v not in (float("inf"), float("-inf")) else v
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    return v


def _move_fields(tool, arguments) -> dict:
    """Which move a workflow call named and the risk class it was judged at (contract section 8, redacted arguments):
    the move's id and own class when the id matches exactly one entry, else no id and the tool's class. Ids and
    classes only, never caller text (#882 L2)."""
    rc = (tool or {}).get("risk_class") if isinstance(tool, dict) else None
    entries = (tool or {}).get("transitions") if isinstance(tool, dict) else None
    if not isinstance(entries, list):
        return {"transition_id": None, "risk_class": rc}
    tid = arguments.get("transition_id") if isinstance(arguments, dict) else None
    hits = [e for e in entries if isinstance(e, dict) and isinstance(tid, str) and e.get("id") == tid]
    if len(hits) != 1:
        return {"transition_id": None, "risk_class": rc}
    return {"transition_id": tid, "risk_class": hits[0].get("risk_class")}


def _risk(tool) -> int:
    rc = tool.get("risk_class")
    return _RANK.get(rc, 4) if isinstance(rc, str) else 4  # unknown or malformed class rates as R4


def _is_export(tool) -> bool:
    """Bulk export is egress (contract section 11): it counts as an effect for the taint rule (Q-900)."""
    perm = (tool.get("requires") or {}).get("permission") if isinstance(tool.get("requires"), dict) else None
    name = tool.get("name")
    return ((isinstance(perm, dict) and isinstance(perm.get("action"), str)
                                       and perm["action"].strip().lower() == "export")
            or (isinstance(name, str) and name.strip().lower().endswith(".export"))
            or (isinstance(tool.get("effects"), dict) and "export" in tool["effects"]
                and tool["effects"]["export"] is not False))  # fail closed: only exactly False or absent is no export


def _has_effect(tool) -> bool:
    eff = tool.get("effects")
    return not isinstance(eff, dict) or any(eff.get(k) is not False for k in _EFFECTS) or _is_export(tool)


def _is_read(tool) -> bool:
    """A read only when it says read, rates R0 and has no effect (a read is always R0, contract section 11)."""
    return tool.get("kind") == "read" and tool.get("risk_class") == "R0" and not _has_effect(tool)


def _gate(req, tool, narrowed=False, taint_risk=None) -> bool:
    """True when the call must stop for an approval. There is no approval store in this slice, so such a call is
    refused. `req.agent_class` and `req.tainted` are already exact booleans (anything else was made True).
    Floor for every caller: R3 and above and `approval.decide` (R4 always needs a second approver, prompt-injection-
    defence 4.5 rule 1). A missing or malformed approval or effects block, and a transition tool not narrowed to one
    move by `narrow_transition`, count as gated; a narrowed move is gated on its own risk class and approval.
    Taint (contract section 4.1 since 0.6.0, ADR-0132, Q-900 option c): ignored for a human only on R0 and R1 tools
    with no effect or export. On a narrowed move the taint rules use `taint_risk`, the riskier of the move and its tool
    (Q-919 interim: contract 4.1 names tools)."""
    appr, risk = tool.get("approval"), _risk(tool)
    trisk = max(risk, taint_risk) if isinstance(taint_risk, int) else risk
    name = tool.get("name")
    if risk >= 3 or (isinstance(name, str) and name.strip().lower() == "approval.decide"):
        return True
    if not isinstance(appr, dict) or not isinstance(tool.get("effects"), dict) or ("transitions" in tool and not narrowed):
        return True
    if appr.get("required") is not False or appr.get("conditional") is not False or appr.get("rules") != []:
        return True
    if req.agent_class and (risk >= 2 or appr.get("agent_required") is not False or (req.tainted and trisk >= 1)):
        return True
    return bool(req.tainted and (_has_effect(tool) or trisk >= 2))


class ToolCallService:
    def __init__(self, tools: list[dict], *, store: DedupStore, engine, authorizer, audit, clock=time.time):
        named = [t for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)]
        if len({t["name"] for t in named}) != len(named):
            raise ValueError("duplicate tool names: the tool set is refused")
        self._tools = {t["name"]: copy.deepcopy(t) for t in named}  # private snapshot: gates never read a caller's dict
        self._store, self._engine, self._auth, self._audit, self._clock = store, engine, authorizer, audit, clock

    def call(self, req: CallRequest) -> dict:
        t0, audit_id = self._clock(), "aud_" + uuid.uuid4().hex
        key = req.idempotency_key
        if isinstance(key, str) and _UUID.fullmatch(key):
            key = key.lower()  # three spellings of one UUID are one key
        # exact booleans only: None, 0, "" or "no" is an agent and tainted (fail closed)
        req = dataclasses.replace(req, agent_class=req.agent_class is not False, tainted=req.tainted is not False,
                                  idempotency_key=key)
        tool = self._tools.get(req.tool) if isinstance(req.tool, str) else None
        ahash = None
        seen: dict = {}  # for the audit record only: the caller's loaded roles, or the closed word of a denial
        # claimed roles, for the audit record only: anything but a list or tuple of text is refused, and the record gets none
        roles_ok = isinstance(req.role_ids, (list, tuple)) and all(isinstance(x, str) for x in req.role_ids)
        if not roles_ok:
            req = dataclasses.replace(req, role_ids=())
        try:
            req = dataclasses.replace(req, arguments=copy.deepcopy(req.arguments))  # guarded: an uncopyable value is a refusal, audited
            resp = self._run(req, tool, audit_id, seen) if roles_ok else _err("permission_denied")
            ahash = self._hash(req.arguments)
        except Exception:  # any bug fails closed with no detail
            resp = _err("internal_error")
        except BaseException:
            # the engine may have been reached: leave the pending key (never re-sent), write the terminal record
            self._record(req, tool, _unknown(), audit_id, self._hash(req.arguments), t0, seen)
            raise
        try:
            return self._record(req, tool, resp, audit_id, ahash, t0, seen)
        except Exception:
            # a terminal record is always attempted, even when the full record cannot be built (the effect may have happened)
            try:
                self._audit.write({"audit_id": audit_id, "record_id": f"{audit_id}:{resp.get('status')}", "ts": t0,
                                   "tenant_id": _field(req.tenant_id), "user_id": _field(req.user_id), "tool": _field(req.tool),
                                   "arguments_hash": ahash, "status": resp.get("status"),
                                   "error_code": _field((resp.get("error") or {}).get("code")),
                                   "outcome": _field(((resp.get("error") or {}).get("details") or {}).get("outcome")),
                                   "reason": _field(((resp.get("error") or {}).get("details") or {}).get("reason"))})
            except Exception:
                pass
            return {**_audit_down(tool, resp), "audit_id": audit_id}

    @staticmethod
    def _hash(arguments):
        try:
            return "sha256:" + hashlib.sha256(canonical(arguments).encode("utf-8")).hexdigest()
        except (ValueError, TypeError):
            return None

    def _record(self, req, tool, resp, audit_id, ahash, t0, seen) -> dict:
        rec = {"audit_id": audit_id, "ts": t0, "tenant_id": req.tenant_id, "user_id": req.user_id,
               "role_ids": _ids(seen.get("role_ids")), "roles_loaded": "role_ids" in seen,
               "claimed_role_ids": _ids(req.role_ids),  # what the request said about itself; it decides nothing
               "denied_by": seen.get("denied_by"), "agent_id": _cap(req.agent_id, 64),
               "session_id": req.session_id, "tool": req.tool,
               "tool_version": (tool or {}).get("version"), "blueprint_revision": ((tool or {}).get("source") or {}).get("blueprint_revision"),
               "idempotency_key": req.idempotency_key, "arguments_hash": ahash, "agent_class": req.agent_class, "tainted": req.tainted, "status": resp["status"],
               "error_code": (resp.get("error") or {}).get("code"),
               "outcome": ((resp.get("error") or {}).get("details") or {}).get("outcome"),
               "reason": ((resp.get("error") or {}).get("details") or {}).get("reason"), "approval_id": None,
               "latency_ms": int((self._clock() - t0) * 1000), "replayed": bool(resp.get("replayed")),
               **_move_fields(tool, req.arguments)}
        rec = {k: (v if k in ("role_ids", "claimed_role_ids") else _field(v)) for k, v in rec.items()}
        rec["record_id"] = f"{audit_id}:{resp['status']}"  # the sink is idempotent on record_id, so the retry below cannot duplicate
        for attempt in (1, 2):  # one retry; a durable spool belongs to the gateway rows (ADR-0069)
            try:
                self._audit.write(rec)
                break
            except Exception:
                if attempt == 2:
                    return {**_audit_down(tool, resp), "audit_id": audit_id}  # a stored effect is returned on retry with the same key
        return {**resp, "audit_id": audit_id}

    def stuck_pending(self, tenant_id: str) -> int:
        """Hook for the alert on keys stuck pending (ADR-0069 2.12): how many unknown outcomes need a human."""
        return self._store.stuck_pending(tenant_id)

    def _audit_start(self, req, tool, audit_id, ahash) -> bool:
        try:
            self._audit.write({"audit_id": audit_id, "record_id": f"{audit_id}:started", "ts": self._clock(), "tenant_id": _cap(req.tenant_id), "user_id": _cap(req.user_id),
                               "tool": _cap(req.tool), "arguments_hash": ahash, "status": "started",
                               "agent_class": req.agent_class, "tainted": req.tainted,
                               **{k: _field(v) for k, v in _move_fields(tool, req.arguments).items()}})
            return True
        except Exception:
            return False

    def _ask(self, ask, req, tool, seen, *stored) -> Allowed:
        """One question to the authorizer port. Anything but an `Allowed` is a denial."""
        try:
            allowed = ask(self._port_req(req), copy.deepcopy(tool), *copy.deepcopy(stored))
            if type(allowed) is not Allowed:
                raise Denied("no_answer")
        except Denied as d:
            seen["denied_by"] = d.reason
            if d.role_ids is not None:
                seen["role_ids"] = d.role_ids
            raise
        except Exception:
            seen["denied_by"] = "check_failed"
            raise Denied("check_failed") from None
        seen["role_ids"] = allowed.role_ids
        return allowed

    def _run(self, req, tool, audit_id, seen) -> dict:
        if not all(isinstance(x, str) and x for x in (req.tenant_id, req.user_id)):
            return _err("unauthenticated")
        if tool is None:
            return _err("unknown_tool")
        if not isinstance(req.arguments, dict):
            return _err("invalid_arguments", fields=[""])
        ahash = self._hash(req.arguments)
        write = not _is_read(tool)  # missing or unknown kind, a risk above R0 or any effect is a write
        if ahash is None or (write and not (isinstance(req.idempotency_key, str) and _KEY.fullmatch(req.idempotency_key))):
            return _err("invalid_arguments", fields=["/idempotency_key" if ahash else ""])
        fields = sorted(set(_schema_fields(tool, req.arguments)) | set(quantity_violations(tool, req.arguments)))
        if fields:
            return _err("invalid_arguments", fields=fields)
        whole_risk = _risk(tool)
        move, refusal = narrow_transition(tool, req.arguments)
        narrowed = "transitions" in tool and move is not None  # set before `tool` is replaced by the move (#882 item 24)
        if refusal == "invalid_arguments":
            return _err(refusal, fields=["/transition_id"])
        tool = move if move is not None else tool  # a move that cannot be narrowed is authorised on the whole tool
        if self._auth is None:
            return _err("permission_denied")
        try:
            allowed = self._ask(self._auth.authorize_call, req, tool, seen)
        except Denied as d:
            return _denied(d)
        if req.agent_class and tool.get("agent_creatable") is not True:  # before the refusal: an agent-forbidden call
            return _err("permission_denied")  # must never become a pending approval (#882 L4)
        if refusal:  # disclosed only to a caller the authorizer allows (contract section 4: roles before approval)
            return _err(refusal)
        if _gate(req, tool, narrowed, whole_risk if narrowed else None):
            return _err("approval_required")
        if not self._audit_start(req, tool, audit_id, ahash):
            return _err("audit_unavailable")  # no audit record, no execution
        if not write:
            return self._execute(req, tool, allowed, seen)
        try:
            state, stored = self._store.reserve(req.tenant_id, req.tool, req.idempotency_key, req.user_id, ahash)
        except DedupError:
            return _err("internal_error")
        if state == "conflict":
            return _err("idempotency_conflict")
        if state == "unknown":
            return _unknown()
        if state == "in_progress":
            e = _err("engine_error", reason="in_progress")
            e["error"]["retryable"] = True
            return e
        if state == "replay":
            try:
                allowed = self._ask(self._auth.authorize_replay, req, tool, seen, stored)
                shown = {"result": allowed.disclose(stored["result"])} if stored["status"] == "ok" else {}
            except Denied as d:
                return _denied(d)
            return {**stored, **shown, "replayed": True}
        out = self._execute(req, tool, None, seen)
        unknown = (out.get("error") or {}).get("details", {}).get("outcome") == "unknown"
        try:
            if unknown:
                self._store.mark_unknown(req.tenant_id, req.tool, req.idempotency_key)  # never expires, never re-sent, counted
            else:
                self._store.finish(req.tenant_id, req.tool, req.idempotency_key, out)
        except DedupError:
            pass  # the key stays pending: a retry reports in_progress and never re-sends
        return out

    @staticmethod
    def _port_req(req):
        return dataclasses.replace(req, arguments=copy.deepcopy(req.arguments))

    def _execute(self, req, tool, allowed, seen) -> dict:
        """Rights are asked again at the last moment they matter: a write just before the engine, a read just before its
        result is shown. A right removed since the first check therefore stops the call; a stored denial is final for
        its key."""
        write = not _is_read(tool)
        try:
            if write:
                allowed = self._ask(self._auth.authorize_call, req, tool, seen)
        except Denied as d:
            return _denied(d)
        try:
            result = self._engine.execute(req.tenant_id, req.user_id, copy.deepcopy(allowed.tool), copy.deepcopy(req.arguments))
        except EngineRefused as refused:  # provably nothing written: a plain failure
            seen["denied_by"] = refused.reason
            return _err(refused.code)
        except Exception:
            # a timeout or any other failure on a write may have posted: unknown, stored, never re-sent, no engine text
            return _unknown() if write else _err("engine_error")
        try:
            if not write:
                allowed = self._ask(self._auth.authorize_call, req, tool, seen)
            result = _jsonable(allowed.disclose(result))
            canonical(result)
        except Denied as d:
            seen["denied_by"] = d.reason
            return _denied(d) if not write else _unknown()
        except Exception:
            # the effect happened: never report it as a failure a retry could repeat (ADR-0069 4.2)
            return _unknown()
        return {"status": "ok", "result": result}
