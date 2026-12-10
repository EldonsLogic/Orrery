"""Fail-closed `redact` check for model calls (PLT-043; contracts/model-call.md 0.4.0 section 3; ADR-0053 Decisions 7, 10).

The gateway never redacts and never calls a model to do it. It reads each block's personal-data (PD) status as the
contract defines it, verifies a `redact` item with the reviewed rules of the deterministic step, and refuses:
- `invalid_request` / `schema`: a contract_version other than 0.3.0 or 0.4.0, or a schema-level break of the PD and
  redact rules (redact under 0.3.0, redact without parents or `pd_none`, redact with `pd`, `parents` plus `pd_none`
  without redact), or any input the check cannot read;
- `region_policy_refused` / `policy_missing`: no region policy, or one whose `pd_may_leave` is not exactly a bool;
- `region_policy_refused` / `pd_not_allowed`: the policy says PD may not leave and a block counts as PD.
A `redact` item that fails verification is not a refusal of its own: per the contract it counts as PD.

Profiles: `verify_redacted` is loaded by file path from services/operate/runtime/redact.py (one Tier 3 reviewed source;
importing the `operate.runtime` package would pull in the whole agent runtime). If it cannot be loaded or raises, the
item counts as PD. A tenant-config block counts as PD: no Blueprint entry resolver is wired here (unreadable is PD).

Every refusal goes to the caller's security log channel before it is raised; the gateway defines no record format and
passes only the code, the reason and the call_id (null unless it matches the contract id pattern), never content.
A missing channel, or a channel that raises, gives SecurityLogUnavailable: the call is never passed. Passes are not
logged. Getting through this check is "no refusal from this check", not "allowed": data class, consent, budget,
reference and filter checks are elsewhere."""
from __future__ import annotations

import copy
import dataclasses
import importlib.util
import re
import threading
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Protocol

SUPPORTED_VERSIONS = frozenset({"0.3.0", "0.4.0"})
TRUST = frozenset({"platform", "tenant_config", "user", "untrusted"})
TRANSFORMS = frozenset({"ocr", "parse", "normalise", "summarise", "translate", "model_output", "memory_read", "redact"})
DERIVED_TRANSFORMS = frozenset({"summarise", "translate", "model_output", "memory_read"})
_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
REDACT_STEP_PATH = Path(__file__).resolve().parents[1] / "operate" / "runtime" / "redact.py"


class SecurityLog(Protocol):
    """Platform security stream channel, passed in by the caller and bound to the verified principal (ADR-0053
    Decision 10). It must persist the refusal before it returns and raise if it cannot."""

    def record_refusal(self, *, check: str, code: str, reason: str, call_id: str | None) -> None: ...


class RegionPolicy(Protocol):
    """The tenant's market policy for this call (PLT-010). Only `pd_may_leave is True` lets PD through this check."""

    pd_may_leave: bool


class RedactCheckRefused(Exception):
    """A contract refusal (section 5): nothing was reserved or charged."""

    def __init__(self, call_id: str | None, code: str, reason: str):
        super().__init__(f"{code}:{reason}")
        self.call_id, self.code, self.reason = call_id, code, reason

    def as_refusal(self) -> dict[str, Any]:
        return {"kind": "refusal", "call_id": self.call_id, "code": self.code, "reason": self.reason,
                "retryable": False, "reservation_released": True}


class SecurityLogUnavailable(Exception):
    """The security log channel is missing or failed. Not a contract code (the contract has none for it); the caller
    must treat it as a non-retryable refusal. `refusal` is the refusal that could not be logged, if any."""

    def __init__(self, refusal: RedactCheckRefused | None):
        super().__init__("security_log_unavailable")
        self.refusal = refusal


_lock = threading.Lock()
_step: list[ModuleType] = []


def _load_step() -> ModuleType:
    """The reviewed redact step, loaded once from the fixed REDACT_STEP_PATH; no caller input reaches the path."""
    with _lock:
        if not _step:
            spec = importlib.util.spec_from_file_location("_gateway_reviewed_redact_step", REDACT_STEP_PATH)  # engine-import-check: repo-owned-loader fixed module constant REDACT_STEP_PATH (services/operate/runtime/redact.py), no caller input
            if spec is None or spec.loader is None:
                raise ImportError("redact step not found")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            _step.append(module)
        return _step[0]


def _load_verifier() -> Callable[[dict], bool]:
    return _load_step().verify_redacted


def _verified(item: dict) -> bool:
    try:
        return _load_verifier()(item) is True
    except Exception:  # noqa: BLE001 - a step that cannot load or run verifies nothing: the item stays PD
        return False


def _str_list(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def _check_schema(request: dict, version: str) -> None:
    """The schema-level PD and redact rules; raises ValueError on a break."""
    blocks = request["blocks"]
    if not isinstance(blocks, list) or not blocks:
        raise ValueError
    for b in blocks:
        if not isinstance(b, dict) or b.get("trust") not in TRUST:
            raise ValueError
        flags, parents, transform = b.get("flags", []), b.get("parents", []), b.get("transform")
        if not _str_list(flags) or not _str_list(parents) or (transform is not None and transform not in TRANSFORMS):
            raise ValueError
        if transform == "redact" and (version != "0.4.0" or not parents or "pd_none" not in flags or "pd" in flags):
            raise ValueError
        if parents and "pd_none" in flags and transform != "redact":
            raise ValueError


def is_pd(block: dict) -> bool:
    """PD status of one block (contract section 3, mirroring the fake port): unreadable or unverifiable counts as PD."""
    if block["trust"] == "platform":
        return False
    if block["trust"] == "tenant_config":
        return True
    flags = block.get("flags", [])
    if "pd" in flags or "pd_none" not in flags:
        return True
    if block.get("transform") == "redact":
        return not _verified(block)
    return bool(block.get("parents")) or block.get("transform") in DERIVED_TRANSFORMS


def _check(request: Any, region_policy: RegionPolicy | None) -> None:
    call_id = request.get("call_id") if isinstance(request, dict) else None
    call_id = call_id if isinstance(call_id, str) and _ID.match(call_id) else None
    try:
        version = request["contract_version"]
        if version not in SUPPORTED_VERSIONS:
            raise ValueError
        _check_schema(request, version)
    except Exception:  # noqa: BLE001 - anything unreadable is a schema refusal, never a pass
        raise RedactCheckRefused(call_id, "invalid_request", "schema") from None
    pd_may_leave = getattr(region_policy, "pd_may_leave", None) if region_policy is not None else None
    if not isinstance(pd_may_leave, bool):
        raise RedactCheckRefused(call_id, "region_policy_refused", "policy_missing")
    if pd_may_leave is not True and any(is_pd(b) for b in request["blocks"]):
        raise RedactCheckRefused(call_id, "region_policy_refused", "pd_not_allowed")


def admit_model_call(request: Any, *, region_policy: RegionPolicy | None, security_log: SecurityLog | None) -> dict:
    """Entry point: return a deep copy of `request` that passed this check (route that copy, not the original), or
    raise RedactCheckRefused (logged first) or SecurityLogUnavailable."""
    if security_log is None or not callable(getattr(security_log, "record_refusal", None)):
        raise SecurityLogUnavailable(None)
    try:
        try:
            snapshot = copy.deepcopy(request)
        except Exception:  # noqa: BLE001
            raise RedactCheckRefused(None, "invalid_request", "schema") from None
        _check(snapshot, region_policy)
    except RedactCheckRefused as refusal:
        try:
            security_log.record_refusal(check="redact", code=refusal.code, reason=refusal.reason,
                                        call_id=refusal.call_id)
        except Exception as exc:  # noqa: BLE001 - an unlogged refusal is still a refusal
            raise SecurityLogUnavailable(refusal) from exc
        raise
    return snapshot


def guarded_execute(router: Any, ctx: Any, request: Any, *, region_policy: RegionPolicy | None,
                    security_log: SecurityLog | None, call_id: str | None = None) -> Any:
    """Hook ahead of MeteredGatewayRouter.execute: check the contract request in `request.payload`, then route the
    checked copy. Nothing reaches the budget precheck or the transport on a refusal."""
    checked = admit_model_call(request.payload, region_policy=region_policy, security_log=security_log)
    return router.execute(ctx, dataclasses.replace(request, payload=checked), call_id=call_id)
