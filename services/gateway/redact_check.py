"""Fail-closed `redact` check for model calls (PLT-043; contracts/model-call.md 0.4.0 section 3; ADR-0053 Decisions 7, 10).

The gateway never redacts and never calls a model to do it. It reads each block's personal-data (PD) status as the
contract defines it, verifies a `redact` item with the reviewed rules of the deterministic step, and refuses:
- `invalid_request` / `missing_trust_label`: a block whose `trust` is missing or not one of the four labels;
- `invalid_request` / `schema`: a `kind` other than `request`, a contract_version other than 0.3.0 or 0.4.0, a request
  or block key outside its schema shape (so no content rides in an extra key or in inline text on a by-reference
  block), a platform or tenant-config block whose `content_id`, `revision_id`, `content_hash` or `data_class` does
  not match its schema pattern or enum, `flags` or `parents` not a list of strings, an unknown transform, a schema-level break of the PD and redact
  rules (redact under 0.3.0, redact without parents or `pd_none`, redact with `pd`, `parents` plus `pd_none` without
  redact), or any input the check cannot read. This is a subset of the schema, not the full schema;
- `region_policy_refused` / `policy_missing`: no region policy, or one whose `pd_may_leave` is not exactly a bool, or
  whose `market` is not exactly one of KNOWN_MARKETS (missing, not a plain str, unknown, other case or padded), or
  either cannot be read. This holds under every policy, `pd_may_leave=True` included;
- `region_policy_refused` / `pd_not_allowed`: the policy says PD may not leave and a block counts as PD.
A `redact` item that fails verification is not a refusal of its own: per the contract it counts as PD.

Market: the host fills `RegionPolicy.market` from the verified tenant through the tenant registry (PLT-010), never from
the request; this check reads no country from the request (`locale`, `metadata`, `caller` or any other field). When
the market is Egypt, a caller-asserted `pd_none` does not clear PD: a conversation item is not PD only when it is a
verified `redact` item (ADR-0053 Decision 7, Q-881; a fixed rule, not a policy setting).

Profiles: `verify_redacted` is loaded by file path from services/operate/runtime/redact.py (one Tier 3 reviewed source;
importing the `operate.runtime` package would pull in the whole agent runtime). If it cannot be loaded or raises, the
item counts as PD. A tenant-config block counts as PD: no Blueprint entry resolver is wired here (unreadable is PD).

Every refusal goes to the caller's security log channel before it is raised; the gateway defines no record format and
passes only the code, the reason and the call_id (null unless it matches the contract id pattern), never content.
A missing channel, an async one, or a channel that raises or returns an awaitable, gives SecurityLogUnavailable: the
call is never passed. Passes are not logged. Getting through this check is "no refusal from this check", not
"allowed": data class, consent, budget, reference and filter checks are elsewhere."""
from __future__ import annotations

import copy
import dataclasses
import importlib.util
import inspect
import re
import threading
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Protocol

SUPPORTED_VERSIONS = frozenset({"0.3.0", "0.4.0"})
# Key sets of contracts/model-call.schema.json (same in 0.3.0 and 0.4.0; every shape is additionalProperties false).
REQUEST_KEYS = frozenset({"kind", "contract_version", "call_id", "idempotency_key", "caller", "tier", "purpose",
                          "prompt_version", "blocks", "tools", "output_schema", "max_output_tokens",
                          "min_output_tokens", "accepts_untrusted", "thread_tainted", "locale", "metadata"})
_REF_KEYS = frozenset({"content_id", "trust", "data_class", "content_hash"})
_ITEM_KEYS = frozenset({"content_id", "trust", "role", "turn", "text", "data_class", "source", "parents", "transform",
                        "flags", "content_hash"})
BLOCK_KEYS = {"platform": _REF_KEYS, "tenant_config": _REF_KEYS | {"revision_id"}, "user": _ITEM_KEYS,
              "untrusted": _ITEM_KEYS}
TRUST = frozenset(BLOCK_KEYS)
TRANSFORMS = frozenset({"ocr", "parse", "normalise", "summarise", "translate", "model_output", "memory_read", "redact"})
DERIVED_TRANSFORMS = frozenset({"summarise", "translate", "model_output", "memory_read"})
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")  # used with fullmatch: no trailing newline
_HASH = re.compile(r"sha256:[0-9a-f]{64}")
# The four ADR-0024 phase-1 markets, spelled as Operate's market resolver spells them
# (services/operate/privacy/policy.py:80). Exact match only: no case-folding, no stripping.
KNOWN_MARKETS = frozenset({"EG", "QA", "SA", "AE"})
EGYPT = "EG"
REF_DATA_CLASSES = {"platform": frozenset({"C0", "C1"}), "tenant_config": frozenset({"C0", "C1", "C2", "C3"})}
REDACT_STEP_PATH = Path(__file__).resolve().parents[1] / "operate" / "runtime" / "redact.py"


class SecurityLog(Protocol):
    """Platform security stream channel, passed in by the caller and bound to the verified principal (ADR-0053
    Decision 10). It must persist the refusal before it returns and raise if it cannot."""

    def record_refusal(self, *, check: str, code: str, reason: str, call_id: str | None) -> None: ...


class RegionPolicy(Protocol):
    """The tenant's market policy for this call (PLT-010), built by the host. Only `pd_may_leave is True` lets PD
    through this check. `market` is one of KNOWN_MARKETS, filled from the verified tenant through the tenant
    registry, never from the request; a missing or unknown market refuses under every policy."""

    pd_may_leave: bool
    market: str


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


class _NoTrustLabel(Exception):
    """A block with a missing or unknown trust label (contract section 3: `missing_trust_label`)."""


def _str_list(v: Any) -> bool:
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def _by_reference(b: dict, trust: str) -> bool:
    """A platform or tenant-config block holds references only: its values match the schema patterns, so no free text
    rides in `content_id`, `revision_id` or `content_hash` of a block that counts as never PD."""
    ids = [b.get("content_id")] + ([b.get("revision_id")] if trust == "tenant_config" else [])
    return (all(isinstance(v, str) and _ID.fullmatch(v) for v in ids)
            and b.get("data_class") in REF_DATA_CLASSES[trust]
            and ("content_hash" not in b
                 or (isinstance(b["content_hash"], str) and _HASH.fullmatch(b["content_hash"]) is not None)))


def _check_schema(request: dict, version: str) -> None:
    """The schema subset this check enforces; raises _NoTrustLabel or ValueError on a break."""
    if request.get("kind") != "request" or not set(request) <= REQUEST_KEYS:
        raise ValueError
    blocks = request["blocks"]
    if not isinstance(blocks, list) or not blocks:
        raise ValueError
    for b in blocks:
        if not isinstance(b, dict):
            raise ValueError
        trust = b.get("trust")
        if not isinstance(trust, str) or trust not in TRUST:
            raise _NoTrustLabel
        if not set(b) <= BLOCK_KEYS[trust]:
            raise ValueError
        if trust in REF_DATA_CLASSES and not _by_reference(b, trust):
            raise ValueError
        flags, parents, transform = b.get("flags", []), b.get("parents", []), b.get("transform")
        if not _str_list(flags) or not _str_list(parents) or (transform is not None and transform not in TRANSFORMS):
            raise ValueError
        if transform == "redact" and (version != "0.4.0" or not parents or "pd_none" not in flags or "pd" in flags):
            raise ValueError
        if parents and "pd_none" in flags and transform != "redact":
            raise ValueError


def is_pd(block: dict, market: str) -> bool:
    """PD status of one block (contract section 3, mirroring the fake port): unreadable or unverifiable counts as PD.
    A platform block is not PD only because _check_schema has refused any key outside its by-reference shape.
    `market` is the value _check read once from the policy; in Egypt only a verified redact item clears PD (Q-881)."""
    if block["trust"] == "platform":
        return False
    if block["trust"] == "tenant_config":
        return True
    flags = block.get("flags", [])
    if "pd" in flags or "pd_none" not in flags:
        return True
    if block.get("transform") == "redact":
        return not _verified(block)
    if market == EGYPT:  # ADR-0053 Decision 7, Q-881: a caller-asserted pd_none does not clear PD in Egypt
        return True
    return bool(block.get("parents")) or block.get("transform") in DERIVED_TRANSFORMS


def _check(request: Any, region_policy: RegionPolicy | None) -> None:
    call_id = request.get("call_id") if isinstance(request, dict) else None
    call_id = call_id if isinstance(call_id, str) and _ID.fullmatch(call_id) else None
    try:
        version = request["contract_version"]
        if version not in SUPPORTED_VERSIONS:
            raise ValueError
        _check_schema(request, version)
    except _NoTrustLabel:
        raise RedactCheckRefused(call_id, "invalid_request", "missing_trust_label") from None
    except Exception:  # noqa: BLE001 - anything unreadable is a schema refusal, never a pass
        raise RedactCheckRefused(call_id, "invalid_request", "schema") from None
    try:  # each attribute is read once; the market is never taken from the request
        pd_may_leave = getattr(region_policy, "pd_may_leave", None) if region_policy is not None else None
        market = getattr(region_policy, "market", None) if region_policy is not None else None
    except Exception:  # noqa: BLE001 - a policy that cannot be read is no policy
        pd_may_leave = market = None
    # type() is str, not isinstance: a str subclass could compare equal to a known code and still not be one.
    if not isinstance(pd_may_leave, bool) or type(market) is not str or market not in KNOWN_MARKETS:
        raise RedactCheckRefused(call_id, "region_policy_refused", "policy_missing")
    if pd_may_leave is not True and any(is_pd(b, market) for b in request["blocks"]):
        raise RedactCheckRefused(call_id, "region_policy_refused", "pd_not_allowed")


def admit_model_call(request: Any, *, region_policy: RegionPolicy | None, security_log: SecurityLog | None) -> dict:
    """Entry point: return a deep copy of `request` that passed this check (route that copy, not the original), or
    raise RedactCheckRefused (logged first) or SecurityLogUnavailable."""
    try:
        record = getattr(security_log, "record_refusal", None) if security_log is not None else None
    except Exception:  # noqa: BLE001
        record = None
    if not callable(record) or inspect.iscoroutinefunction(record):  # an un-awaited async channel logs nothing
        raise SecurityLogUnavailable(None)
    try:
        try:
            snapshot = copy.deepcopy(request)
        except Exception:  # noqa: BLE001
            raise RedactCheckRefused(None, "invalid_request", "schema") from None
        _check(snapshot, region_policy)
    except RedactCheckRefused as refusal:
        try:
            result = record(check="redact", code=refusal.code, reason=refusal.reason, call_id=refusal.call_id)
            if inspect.isawaitable(result):
                getattr(result, "close", lambda: None)()
                raise TypeError("security log channel returned an awaitable")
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
