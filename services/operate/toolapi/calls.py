"""Tool API call service (OPR-021, Q-613, Q-557): the checks every tool call passes before and after the engine.

Order, all fail closed: authenticate the caller (identity from the request the runtime built from the verified
principal, never from arguments) -> known tool -> arguments shape and 2-decimal quantities -> authorizer port (roles and
scope, OPR-004; missing, raising or non-True denies) -> agent and tainted approval refusal -> audit start -> durable
deduplication -> a replay is authorised again before it is disclosed -> the engine port runs as the calling user ->
the outcome is stored and audited. Every call writes an audit record without raw arguments (hash only). No route is
registered by this module; the engine, authorizer, audit sink and store are injected, so nothing here reaches a network.
The engine port gets the caller's tenant and user, never a service identity. An engine failure is stored as the
outcome and never re-sent (ADR-0069 4.2)."""
from __future__ import annotations

import hashlib
import re
import time
from decimal import Decimal
import uuid
from dataclasses import dataclass

from .dedup import DedupError, DedupStore
from .quantity import quantity_violations
from .result import canonical

_KEY = re.compile(r"^(?:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9A-HJKMNP-TV-Z]{26})$")
_RETRYABLE = {"invalid_arguments": True, "audit_unavailable": True, "engine_error": False}
_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "R4": 4}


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


def _err(code: str, **details) -> dict:
    return {"status": "error", "error": {"code": code, "message_key": f"errors.{code}",
                                         "retryable": _RETRYABLE.get(code, False), "details": details}}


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


def _unknown() -> dict:
    """The effect may have happened: ADR-0069 4.2 `upstream_timeout_unknown` (a reason, not a catalog code: the error
    catalog has no such id). Class engine_error, never retryable, a new key is a new action."""
    return _err("engine_error", reason="upstream_timeout_unknown", outcome="unknown")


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


def _gate(req, tool) -> bool:
    """True when the call must stop for an approval. No approval store exists in this slice, so such a call is refused.
    A missing or malformed approval or effects block, and any tool with transitions (their own rules, risk and
    agent flags are not enforced here yet), count as fully gated."""
    appr, eff = tool.get("approval"), tool.get("effects")
    if not isinstance(appr, dict) or not isinstance(eff, dict) or "transitions" in tool:
        return True
    if appr.get("required") is not False or appr.get("conditional") is not False or appr.get("rules") != []:
        return True
    if req.agent_class and appr.get("agent_required") is not False:
        return True
    effects = any(eff.get(k) is not False for k in ("ledger", "tax", "external_send"))
    return bool(req.tainted and effects)  # tool-api.md section 10, whoever the caller is


class ToolCallService:
    def __init__(self, tools: list[dict], *, store: DedupStore, engine, authorizer, audit, clock=time.time):
        self._tools = {t["name"]: t for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)}
        self._store, self._engine, self._auth, self._audit, self._clock = store, engine, authorizer, audit, clock

    def call(self, req: CallRequest) -> dict:
        t0, audit_id = self._clock(), "aud_" + uuid.uuid4().hex
        tool = self._tools.get(req.tool) if isinstance(req.tool, str) else None
        ahash = None
        try:
            resp = self._run(req, tool, audit_id)
            ahash = self._hash(req.arguments)
        except Exception:  # any bug fails closed with no detail
            resp = _err("internal_error")
        return self._record(req, tool, resp, audit_id, ahash, t0)

    @staticmethod
    def _hash(arguments):
        try:
            return "sha256:" + hashlib.sha256(canonical(arguments).encode("utf-8")).hexdigest()
        except (ValueError, TypeError):
            return None

    def _record(self, req, tool, resp, audit_id, ahash, t0, status="done") -> dict:
        rec = {"audit_id": audit_id, "ts": t0, "tenant_id": req.tenant_id, "user_id": req.user_id,
               "role_ids": [_cap(x, 64) for x in list(req.role_ids or ())[:50]], "session_id": req.session_id, "tool": req.tool,
               "tool_version": (tool or {}).get("version"), "blueprint_revision": ((tool or {}).get("source") or {}).get("blueprint_revision"),
               "idempotency_key": req.idempotency_key, "arguments_hash": ahash, "status": resp["status"],
               "error_code": (resp.get("error") or {}).get("code"), "approval_id": None,
               "latency_ms": int((self._clock() - t0) * 1000), "replayed": bool(resp.get("replayed"))}
        rec = {k: (v if k == "role_ids" else _field(v)) for k, v in rec.items()}
        rec["record_id"] = f"{audit_id}:{resp['status']}"  # the sink is idempotent on record_id, so the retry below cannot duplicate
        for attempt in (1, 2):  # one retry; a durable spool belongs to the gateway rows (ADR-0069)
            try:
                self._audit.write(rec)
                break
            except Exception:
                if attempt == 2:
                    return {**_err("audit_unavailable"), "audit_id": audit_id}  # a stored effect is returned on retry with the same key
        return {**resp, "audit_id": audit_id}

    def stuck_pending(self, tenant_id: str) -> int:
        """Hook for the alert on keys stuck pending (ADR-0069 2.12): how many unknown outcomes need a human."""
        return self._store.stuck_pending(tenant_id)

    def _audit_start(self, req, tool, audit_id, ahash) -> bool:
        try:
            self._audit.write({"audit_id": audit_id, "record_id": f"{audit_id}:started", "ts": self._clock(), "tenant_id": _cap(req.tenant_id), "user_id": _cap(req.user_id),
                               "tool": _cap(req.tool), "arguments_hash": ahash, "status": "started"})
            return True
        except Exception:
            return False

    def _run(self, req, tool, audit_id) -> dict:
        if not all(isinstance(x, str) and x for x in (req.tenant_id, req.user_id)):
            return _err("unauthenticated")
        if tool is None:
            return _err("unknown_tool")
        if not isinstance(req.arguments, dict):
            return _err("invalid_arguments", fields=[""])
        ahash = self._hash(req.arguments)
        write = tool.get("kind") != "read"  # missing or unknown kind is a write
        if ahash is None or (write and not (isinstance(req.idempotency_key, str) and _KEY.match(req.idempotency_key))):
            return _err("invalid_arguments", fields=["/idempotency_key" if ahash else ""])
        fields = sorted(set(_schema_fields(tool, req.arguments)) | set(quantity_violations(tool, req.arguments)))
        if fields:
            return _err("invalid_arguments", fields=fields)
        try:
            allowed = self._auth.authorize_call(req, tool) if self._auth is not None else False
        except Exception:
            allowed = False
        if allowed is not True:
            return _err("permission_denied")
        risk = _RANK.get(tool.get("risk_class"), 4)  # unknown class rates as R4
        if req.agent_class and not tool.get("agent_creatable"):
            return _err("permission_denied")
        if (req.agent_class and (risk >= 2 or (req.tainted and risk >= 1))) or _gate(req, tool):
            return _err("approval_required")
        if not self._audit_start(req, tool, audit_id, ahash):
            return _err("audit_unavailable")  # no audit record, no execution
        if not write:
            return self._execute(req, tool)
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
                ok = self._auth.authorize_replay(req, tool, stored) is True
            except Exception:
                ok = False
            return {**stored, "replayed": True} if ok else _err("permission_denied")
        out = self._execute(req, tool)
        try:
            self._store.finish(req.tenant_id, req.tool, req.idempotency_key, out)
        except DedupError:
            pass  # the key stays pending: a retry reports in_progress and never re-sends
        return out

    def _execute(self, req, tool) -> dict:
        try:
            result = self._engine.execute(req.tenant_id, req.user_id, tool, req.arguments)
        except Exception:
            return _err("engine_error")  # no engine text, no stack trace
        try:
            result = _jsonable(result)
            canonical(result)
        except Exception:
            # the effect happened: never report it as a failure a retry could repeat (ADR-0069 4.2)
            return _unknown()
        return {"status": "ok", "result": result}
