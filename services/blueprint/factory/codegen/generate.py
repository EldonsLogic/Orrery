"""AI drafts component code and tests from an approved request (BPL-017). Agents draft, humans approve.

Flow: sealed approved record -> gate (no model call unless it passes) -> one model-call-contract request (platform rules
by reference, identifiers as one untrusted block) -> closed-shape parse and text checks -> files written to a NEW folder
with the manifest taken from the approved draft (the model never writes the manifest) -> static analysis (SEC-010).
The result is a `draft`-level candidate. Nothing here runs generated code; `factory.check(..., run_tests=True,
trusted_source=True)` and a named reviewer (ADR-0034) decide anything higher. The model is reached only through a
port that speaks contracts/model-call.md; tests use the fake of PLT-026."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol

from factory.analysis import analyse_component

from . import codes
from .brief import allowed_paths, build_request
from .gate import GateRefused, check_approved
from .parse import OutputRefused, parse_files

_CALLER_KEYS = {"tenant_id", "actor_kind", "actor_id", "correlation_id", "role_ids", "session_id", "on_behalf_of",
                "agent_id", "run_id", "thread_id"}
_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


class ModelPort(Protocol):
    """Anything that implements contracts/model-call.md: `complete(request) -> reply`, raising an object with
    `as_dict()` (the refusal shape) for a refusal. Never a provider SDK."""

    def complete(self, request: dict) -> dict: ...


class RecordSource(Protocol):
    def get(self, request_id: str) -> dict: ...      # ComponentRequests.get: seal and digest verified on every read


@dataclass
class Result:
    status: str                                    # "drafted" | "refused"
    request_id: str
    code: str | None = None
    reason: str | None = None
    out_dir: str | None = None
    files: list = field(default_factory=list)
    analysis: dict | None = None
    call_id: str | None = None
    meter_event_id: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == codes.DRAFTED

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in ("status", "request_id", "code", "reason", "out_dir", "files", "analysis",
                                              "call_id", "meter_event_id")}


def _caller_ok(c: Any) -> bool:
    return (isinstance(c, dict) and {"tenant_id", "actor_kind", "actor_id", "correlation_id", "role_ids"} <= set(c) <= _CALLER_KEYS
            and c["actor_kind"] in ("agent", "system"))


def generate(source: RecordSource, request_id: str, port: ModelPort, caller: dict, out_dir: str | os.PathLike,
             log: Callable[[dict], None], attempt: int = 1) -> Result:
    """Never raises for a bad request, a refusal or a bad reply: each is a refused Result and an audit record.
    `log` receives one record per outcome: ids, codes and hashes, never prompt or generated text."""
    def done(res: Result, **extra) -> Result:
        log({"event": "factory.codegen", "request_id": request_id, "status": res.status, "code": res.code,
             "call_id": res.call_id, "meter_event_id": res.meter_event_id, **extra})
        return res

    def refuse(code, reason, **kw) -> Result:
        return done(Result(codes.REFUSED, str(request_id), code, reason, **kw))

    if not callable(log) or not isinstance(request_id, str) or not _ID.match(request_id) or not _caller_ok(caller) \
            or not isinstance(attempt, int) or attempt < 1:
        return Result(codes.REFUSED, str(request_id)[:128], codes.BAD_CALLER, "malformed caller, request id or log sink")
    out = Path(out_dir)
    if out.exists() or not out.parent.is_dir():
        return refuse(codes.WRITE_FAILED, "output folder must not exist yet and its parent must")
    try:
        rec = source.get(request_id)
        draft = check_approved(rec)
    except GateRefused as e:
        return refuse(e.code, e.reason)
    except Exception:
        return refuse(codes.NOT_APPROVED, "the request could not be read as a sealed approved record")

    req = build_request(rec["id"], rec["draft_digest"], draft, copy.deepcopy(caller), attempt)
    try:
        reply = port.complete(req)
    except Exception as exc:
        as_dict = getattr(exc, "as_dict", None)
        r = as_dict() if callable(as_dict) else None
        if isinstance(r, dict) and r.get("kind") == "refusal":
            return refuse(codes.MODEL_REFUSED, f"{r.get('code')}:{r.get('reason')}", call_id=req["call_id"])
        return refuse(codes.MODEL_FAILED, "the model port failed", call_id=req["call_id"])
    if not isinstance(reply, dict) or reply.get("kind") != "reply" or reply.get("call_id") != req["call_id"] \
            or not isinstance(reply.get("text"), str) or reply.get("tool_calls"):
        return refuse(codes.MODEL_FAILED, "not a contract reply, or it carried tool calls", call_id=req["call_id"])
    meter = reply.get("meter_event_id") if isinstance(reply.get("meter_event_id"), str) else None

    allowed = allowed_paths(draft)
    required = frozenset([t["path"] for t in draft["manifest"]["tests"]] + ["translations.json"])
    try:
        files = parse_files(reply["text"], allowed, required)
    except OutputRefused as e:
        return refuse(e.code, e.reason, call_id=req["call_id"], meter_event_id=meter)

    manifest = copy.deepcopy(draft["manifest"])
    files = {"manifest.json": json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n", **files}
    try:
        out.mkdir()
        for rel, content in files.items():
            p = out / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        res = analyse_component(out, manifest)
    except OSError:
        return refuse(codes.WRITE_FAILED, "could not write the candidate", call_id=req["call_id"], meter_event_id=meter)
    if res.blocked:                                   # fail closed: the written folder is removed, not kept half-trusted
        _remove(out)
        return refuse(codes.ANALYSIS_BLOCK, f"static analysis blocked the output ({len(res.issues)} issues)",
                      analysis=res.as_dict(), call_id=req["call_id"], meter_event_id=meter)
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    return done(Result(codes.DRAFTED, rec["id"], out_dir=str(out), files=sorted(files), analysis=res.as_dict(),
                       call_id=req["call_id"], meter_event_id=meter), files_sha256=digest)


def _remove(path: Path) -> None:
    for p in sorted(path.rglob("*"), reverse=True):
        p.unlink() if p.is_file() or p.is_symlink() else p.rmdir()
    path.rmdir()
